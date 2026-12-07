import json
import logging
from typing import Any, AsyncIterator, Dict

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from src.dependencies import AgenticRAGDep, LangfuseDep
from src.exceptions import LLMBackendError, LLMException
from src.schemas.api.ask import AgenticAskResponse, AskRequest, FeedbackRequest, FeedbackResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["agentic-rag"])


def _to_response(result: Dict[str, Any], request: AskRequest) -> AgenticAskResponse:
    """Build the response body from :meth:`AgenticRAGService.ask`'s result."""
    return AgenticAskResponse(
        query=result["query"],
        answer=result["answer"],
        sources=result.get("sources", []),
        citations=result.get("citations", []),
        chunks_used=result.get("chunks_used", 0),
        search_mode=result.get("search_mode") or ("hybrid" if request.use_hybrid else "bm25"),
        llm_backend=result.get("llm_backend"),
        model=result.get("model"),
        reasoning_steps=result.get("reasoning_steps", []),
        retrieval_attempts=result.get("retrieval_attempts", 0),
        rewritten_query=result.get("rewritten_query"),
        trace_id=result.get("trace_id"),
    )


def _sse(payload: Dict[str, Any]) -> str:
    return f"data: {json.dumps(payload)}\n\n"


@router.post("/ask-agentic", response_model=AgenticAskResponse)
async def ask_agentic(
    request: AskRequest,
    agentic_rag: AgenticRAGDep,
) -> AgenticAskResponse:
    """
    Agentic RAG endpoint with intelligent retrieval and query refinement.

    Honors the same AskRequest contract as /ask:
    query, top_k, use_hybrid, model, llm_backend, categories, domains.

    Every graph node (guardrail, grade, rewrite, generate) runs on the backend
    resolved for this request, not on a fixed local Ollama.

    Features:
    - Decides if retrieval is needed
    - Grades document relevance
    - Rewrites queries if needed
    - Provides reasoning transparency

    The agent will automatically:
    1. Determine if the question requires research paper retrieval
    2. If needed, search for relevant papers (scoped by categories/domains)
    3. Grade retrieved documents for relevance
    4. Rewrite the query if documents aren't relevant
    5. Generate an answer with citations

    Args:
        request: Question and parameters
        agentic_rag: Injected agentic RAG service

    Returns:
        Answer with sources and reasoning steps

    Raises:
        HTTPException: If processing fails
    """
    try:
        result = await agentic_rag.ask(
            query=request.query,
            model=request.model,
            top_k=request.top_k,
            use_hybrid=request.use_hybrid,
            categories=request.categories,
            domains=request.domains,
            llm_backend=request.llm_backend,
        )

        return _to_response(result, request)

    except LLMBackendError as e:
        # Unknown / unconfigured / conflicting backend: the caller can fix this.
        raise HTTPException(status_code=422, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except LLMException as e:
        # Backend reachable but failing (or unreachable): name the backend.
        raise HTTPException(status_code=502, detail=f"LLM backend error: {str(e)}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error processing question: {str(e)}")


@router.post(
    "/ask-agentic/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}},
)
async def ask_agentic_stream(
    request: AskRequest,
    agentic_rag: AgenticRAGDep,
) -> StreamingResponse:
    """
    Agentic RAG with the answer streamed as it is written.

    Same request and the same agent as ``/ask-agentic``. The response is
    Server-Sent Events, one JSON object per ``data:`` line:

    - ``{"step": "<node>"}`` when the agent starts a step (``guardrail``,
      ``retrieve``, ``tool_retrieve``, ``grade_documents``, ``rewrite_query``,
      ``generate_answer``, ``out_of_scope``);
    - ``{"chunk": "<text>"}`` for each piece of the answer while it is written;
    - ``{"done": true, ...}`` last, with the ``/ask-agentic`` response fields.
      Its ``answer`` is the final one; show it instead of the streamed text;
    - ``{"error": "<detail>"}`` if the run fails after the stream started.

    An empty question or an unknown/unconfigured backend is answered with
    422 before the stream starts, as in ``/ask-agentic``.
    """
    try:
        events = agentic_rag.ask_stream(
            query=request.query,
            model=request.model,
            top_k=request.top_k,
            use_hybrid=request.use_hybrid,
            categories=request.categories,
            domains=request.domains,
            llm_backend=request.llm_backend,
        )
    except (LLMBackendError, ValueError) as e:
        raise HTTPException(status_code=422, detail=str(e))

    async def generate() -> AsyncIterator[str]:
        try:
            async for event in events:
                kind = event.get("type")
                if kind == "step":
                    yield _sse({"step": event["node"]})
                elif kind == "token":
                    yield _sse({"chunk": event["text"]})
                elif kind == "result":
                    body = _to_response(event["result"], request).model_dump(mode="json")
                    yield _sse({"done": True, **body})
        except LLMException as e:
            logger.error(f"Agentic stream failed on the LLM backend: {e}")
            yield _sse({"error": f"LLM backend error: {e}"})
        except Exception as e:
            logger.error(f"Agentic stream failed: {e}")
            yield _sse({"error": f"Error processing question: {e}"})
        finally:
            await events.aclose()

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/feedback", response_model=FeedbackResponse)
async def submit_feedback(
    request: FeedbackRequest,
    langfuse_tracer: LangfuseDep,
) -> FeedbackResponse:
    """
    Submit user feedback for an agentic RAG response.

    This endpoint allows users to rate the quality of answers and provide
    optional comments. Feedback is tracked in Langfuse for continuous improvement.

    Args:
        request: Feedback data including trace_id, score, and optional comment
        langfuse_tracer: Injected Langfuse tracer service

    Returns:
        FeedbackResponse indicating success or failure

    Raises:
        HTTPException: If feedback submission fails
    """
    try:
        if not langfuse_tracer:
            raise HTTPException(status_code=503, detail="Langfuse tracing is disabled. Cannot submit feedback.")

        success = langfuse_tracer.submit_feedback(
            trace_id=request.trace_id,
            score=request.score,
            comment=request.comment,
        )

        if success:
            # Flush to ensure feedback is sent immediately
            langfuse_tracer.flush()

            return FeedbackResponse(success=True, message="Feedback recorded successfully")
        else:
            raise HTTPException(status_code=500, detail="Failed to submit feedback to Langfuse")

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error submitting feedback: {str(e)}")
