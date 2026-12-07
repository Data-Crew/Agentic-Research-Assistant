import asyncio
import logging
import time
from contextlib import suppress
from typing import Any, AsyncIterator, Callable, Dict, List, Optional

from langchain_core.messages import AIMessageChunk, HumanMessage
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import tools_condition
from src.schemas.api.citation import citations_from_dicts
from src.services.embeddings.jina_client import JinaEmbeddingsClient
from src.services.langfuse.client import LangfuseTracer
from src.services.llm.registry import LLMClientRegistry, ResolvedLLM
from src.services.opensearch.client import OpenSearchClient

from .config import GraphConfig
from .context import Context
from .nodes import (
    ainvoke_generate_answer_step,
    ainvoke_grade_documents_step,
    ainvoke_guardrail_step,
    ainvoke_out_of_scope_step,
    ainvoke_retrieve_step,
    ainvoke_rewrite_query_step,
    ainvoke_tool_retrieve_step,
    continue_after_guardrail,
)
from .state import AgentState

logger = logging.getLogger(__name__)

# Node whose LLM tokens are the answer; the other nodes' tokens are internal JSON.
ANSWER_NODE = "generate_answer"

StreamEvent = Dict[str, Any]
EventSink = Callable[[StreamEvent], None]


def _chunk_text(content: Any) -> str:
    """Text of a streamed message chunk (a string, or a list of content blocks)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text") or ""))
        return "".join(parts)
    return ""


class AgenticRAGService:
    """Agentic RAG service

    This implementation uses:
    - context_schema for dependency injection
    - Runtime[Context] for type-safe access in nodes
    - Direct client invocation (no pre-built runnables)
    - Lightweight nodes as pure functions
    """

    def __init__(
        self,
        opensearch_client: OpenSearchClient,
        llm_registry: LLMClientRegistry,
        embeddings_client: JinaEmbeddingsClient,
        langfuse_tracer: Optional[LangfuseTracer] = None,
        graph_config: Optional[GraphConfig] = None,
    ):
        """Initialize agentic RAG service.

        :param opensearch_client: Client for document search
        :param llm_registry: Registry resolving each request to a backend client
        :param embeddings_client: Client for embeddings
        :param langfuse_tracer: Optional Langfuse tracer
        :param graph_config: Configuration for graph execution
        """
        self.opensearch = opensearch_client
        self.llm_registry = llm_registry
        self.embeddings = embeddings_client
        self.langfuse_tracer = langfuse_tracer
        self.graph_config = graph_config or GraphConfig()

        logger.info("Initializing AgenticRAGService with configuration:")
        logger.info(f"  Default backend: {llm_registry.default_backend.value}")
        logger.info(f"  Model: {self.graph_config.model or '(per-request default)'}")
        logger.info(f"  Top-k: {self.graph_config.top_k}")
        logger.info(f"  Hybrid search: {self.graph_config.use_hybrid}")
        logger.info(f"  Max retrieval attempts: {self.graph_config.max_retrieval_attempts}")
        logger.info(f"  Guardrail threshold: {self.graph_config.guardrail_threshold}")

        # Build graph once (no runnables needed!)
        self.graph = self._build_graph()
        logger.info("✓ AgenticRAGService initialized successfully")

    def _build_graph(self):
        """Build and compile the LangGraph workflow.

        Uses context_schema for type-safe dependency injection.
        Nodes are lightweight functions that receive Runtime[Context].

        :returns: Compiled graph ready for invocation
        """
        logger.info("Building LangGraph workflow with context_schema")

        # Create workflow with AgentState and Context schema
        workflow = StateGraph(AgentState, context_schema=Context)

        # Custom tool_retrieve reads per-request filters from Runtime Context
        # (top_k, use_hybrid, categories, domains) — graph is not rebuilt per request.
        logger.info("Adding nodes to workflow graph")
        workflow.add_node("guardrail", ainvoke_guardrail_step)
        workflow.add_node("out_of_scope", ainvoke_out_of_scope_step)
        workflow.add_node("retrieve", ainvoke_retrieve_step)
        workflow.add_node("tool_retrieve", ainvoke_tool_retrieve_step)
        workflow.add_node("grade_documents", ainvoke_grade_documents_step)
        workflow.add_node("rewrite_query", ainvoke_rewrite_query_step)
        workflow.add_node("generate_answer", ainvoke_generate_answer_step)

        # Add edges
        logger.info("Configuring graph edges and routing logic")

        # Start → guardrail validation
        workflow.add_edge(START, "guardrail")

        # Guardrail → route based on score
        workflow.add_conditional_edges(
            "guardrail",
            continue_after_guardrail,
            {
                "continue": "retrieve",
                "out_of_scope": "out_of_scope",
            },
        )

        # Out of scope → END
        workflow.add_edge("out_of_scope", END)

        # Retrieve node creates tool call
        workflow.add_conditional_edges(
            "retrieve",
            tools_condition,
            {
                "tools": "tool_retrieve",
                END: END,
            },
        )

        # After tool retrieval → grade documents
        workflow.add_edge("tool_retrieve", "grade_documents")

        # After grading → route based on relevance
        workflow.add_conditional_edges(
            "grade_documents",
            lambda state: state.get("routing_decision", "generate_answer"),
            {
                "generate_answer": "generate_answer",
                "rewrite_query": "rewrite_query",
            },
        )

        # After rewriting → try retrieve again
        workflow.add_edge("rewrite_query", "retrieve")

        # After answer generation → done
        workflow.add_edge("generate_answer", END)

        # Compile graph
        logger.info("Compiling LangGraph workflow")
        compiled_graph = workflow.compile()
        logger.info("✓ Graph compilation successful")

        return compiled_graph

    async def ask(
        self,
        query: str,
        user_id: str = "api_user",
        model: Optional[str] = None,
        top_k: Optional[int] = None,
        use_hybrid: Optional[bool] = None,
        categories: Optional[List[str]] = None,
        domains: Optional[List[str]] = None,
        llm_backend: Optional[str] = None,
    ) -> dict:
        """Ask a question using agentic RAG.

        :param query: User question
        :param user_id: User identifier for tracing
        :param model: Optional model override, optionally ``backend/``-prefixed
        :param top_k: Optional retrieval size override
        :param use_hybrid: Optional hybrid search override
        :param categories: Optional arXiv category filters
        :param domains: Optional corpus domain tags / playbook ids
        :param llm_backend: Optional generation backend ("ollama" or "dgx")
        :returns: Dictionary with answer, sources, reasoning steps, and metadata
        :raises ValueError: If query is empty
        :raises LLMBackendError: If the requested backend is unknown or unconfigured
        """
        resolved, top_k_to_use, use_hybrid_to_use = self._prepare(query, model, top_k, use_hybrid, llm_backend)
        return await self._execute(query, resolved, user_id, top_k_to_use, use_hybrid_to_use, categories, domains, on_event=None)

    def ask_stream(
        self,
        query: str,
        user_id: str = "api_user",
        model: Optional[str] = None,
        top_k: Optional[int] = None,
        use_hybrid: Optional[bool] = None,
        categories: Optional[List[str]] = None,
        domains: Optional[List[str]] = None,
        llm_backend: Optional[str] = None,
    ) -> AsyncIterator[StreamEvent]:
        """Ask like :meth:`ask`, yielding events while the graph runs.

        The question and the backend are checked here, before anything runs,
        so the caller can answer those errors with an HTTP status. The events:

        - ``{"type": "step", "node": <graph node>}`` when a node starts;
        - ``{"type": "token", "text": <text>}`` for each piece of the answer
          that ``generate_answer`` writes (the other nodes' tokens are not sent);
        - ``{"type": "result", "result": <same dict as ask()>}`` once, last.

        The final answer in ``result`` is authoritative: it can differ from the
        streamed text, for example when the node falls back to an error
        message. A failure during the run is raised from the iterator.

        :raises ValueError: If query is empty
        :raises LLMBackendError: If the requested backend is unknown or unconfigured
        """
        resolved, top_k_to_use, use_hybrid_to_use = self._prepare(query, model, top_k, use_hybrid, llm_backend)
        return self._stream_events(query, resolved, user_id, top_k_to_use, use_hybrid_to_use, categories, domains)

    async def _stream_events(
        self,
        query: str,
        resolved: ResolvedLLM,
        user_id: str,
        top_k: int,
        use_hybrid: bool,
        categories: Optional[List[str]],
        domains: Optional[List[str]],
    ) -> AsyncIterator[StreamEvent]:
        """Run the graph in its own task and relay its events.

        The task keeps the Langfuse span context inside one task: an async
        generator resumes in its consumer's context, so opening the span here
        would detach it in the wrong one. Closing the iterator (a client that
        disconnects) cancels the run.
        """
        queue: asyncio.Queue = asyncio.Queue()

        async def run() -> None:
            try:
                result = await self._execute(
                    query, resolved, user_id, top_k, use_hybrid, categories, domains, on_event=queue.put_nowait
                )
                queue.put_nowait({"type": "result", "result": result})
            except Exception as e:
                queue.put_nowait({"type": "error", "error": e})

        task = asyncio.create_task(run())
        try:
            while True:
                event = await queue.get()
                if event["type"] == "error":
                    raise event["error"]
                yield event
                if event["type"] == "result":
                    return
        finally:
            if not task.done():
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    def _prepare(
        self,
        query: str,
        model: Optional[str],
        top_k: Optional[int],
        use_hybrid: Optional[bool],
        llm_backend: Optional[str],
    ) -> tuple[ResolvedLLM, int, bool]:
        """Validate the question and resolve the backend, model and search settings."""
        # Validate input before touching any backend
        if not query or len(query.strip()) == 0:
            logger.error("Empty query received")
            raise ValueError("Query cannot be empty")

        # Resolve the backend once; every node then uses this same client.
        resolved = self.llm_registry.resolve(
            model=model or self.graph_config.model,
            llm_backend=llm_backend,
        )
        top_k_to_use = top_k if top_k is not None else self.graph_config.top_k
        use_hybrid_to_use = use_hybrid if use_hybrid is not None else self.graph_config.use_hybrid
        return resolved, top_k_to_use, use_hybrid_to_use

    async def _execute(
        self,
        query: str,
        resolved: ResolvedLLM,
        user_id: str,
        top_k_to_use: int,
        use_hybrid_to_use: bool,
        categories: Optional[List[str]],
        domains: Optional[List[str]],
        on_event: Optional[EventSink],
    ) -> dict:
        """Run one request inside its Langfuse trace, streaming when ``on_event`` is set."""
        model_to_use = resolved.model

        logger.info("=" * 80)
        logger.info("Starting Agentic RAG Request")
        logger.info(f"Query: {query}")
        logger.info(f"User ID: {user_id}")
        logger.info(f"Backend: {resolved.backend.value}")
        logger.info(f"Model: {model_to_use}")
        logger.info(f"Top-k: {top_k_to_use} hybrid={use_hybrid_to_use}")
        logger.info(f"Categories: {categories} domains: {domains}")
        logger.info(f"Streaming: {on_event is not None}")
        logger.info("=" * 80)

        # Create trace if Langfuse is enabled (v3 SDK)
        trace = None
        if self.langfuse_tracer and self.langfuse_tracer.client:
            logger.info("Creating Langfuse trace (v3 SDK)")
            metadata = {
                "env": self.graph_config.settings.environment,
                "service": "agentic_rag",
                "top_k": top_k_to_use,
                "use_hybrid": use_hybrid_to_use,
                "llm_backend": resolved.backend.value,
                "model": model_to_use,
                "categories": categories,
                "domains": domains,
                "streaming": on_event is not None,
            }
            # V3 SDK: Use start_as_current_span - will be used with 'with' statement
            trace = self.langfuse_tracer.client.start_as_current_span(
                name="agentic_rag_request",
            )

        # Use proper context manager pattern
        async def _execute_with_trace():
            """Execute the workflow with or without tracing context."""
            if trace is not None:
                with trace as trace_obj:
                    trace_obj.update(
                        input={"query": query},
                        metadata=metadata,
                        user_id=user_id,
                        session_id=f"session_{user_id}",
                    )
                    logger.debug(f"Trace created: {trace_obj}")
                    return await self._run_workflow(
                        query,
                        resolved,
                        user_id,
                        trace_obj,
                        top_k=top_k_to_use,
                        use_hybrid=use_hybrid_to_use,
                        categories=categories,
                        domains=domains,
                        on_event=on_event,
                    )
            else:
                return await self._run_workflow(
                    query,
                    resolved,
                    user_id,
                    None,
                    top_k=top_k_to_use,
                    use_hybrid=use_hybrid_to_use,
                    categories=categories,
                    domains=domains,
                    on_event=on_event,
                )

        try:
            return await _execute_with_trace()
        except Exception as e:
            logger.error(f"Error in Agentic RAG execution: {str(e)}")
            logger.exception("Full traceback:")
            raise

    async def _run_workflow(
        self,
        query: str,
        resolved: ResolvedLLM,
        user_id: str,
        trace,
        top_k: int,
        use_hybrid: bool,
        categories: Optional[List[str]] = None,
        domains: Optional[List[str]] = None,
        on_event: Optional[EventSink] = None,
    ) -> dict:
        """Execute the workflow with the given trace context.

        With ``on_event`` the graph is streamed and its steps and answer tokens
        are passed to it (see :meth:`ask_stream`); the result is the same.
        """
        try:
            start_time = time.time()
            model_to_use = resolved.model

            logger.info("Invoking LangGraph workflow")

            # State initialization
            state_input = {
                "messages": [HumanMessage(content=query)],
                "retrieval_attempts": 0,
                "guardrail_result": None,
                "routing_decision": None,
                "sources": None,
                "relevant_sources": [],
                "relevant_tool_artefacts": None,
                "grading_results": [],
                "metadata": {},
                "original_query": None,
                "rewritten_query": None,
            }

            # Runtime context (dependencies + per-request AskRequest fields)
            runtime_context = Context(
                llm_client=resolved.client,
                opensearch_client=self.opensearch,
                embeddings_client=self.embeddings,
                langfuse_tracer=self.langfuse_tracer,
                trace=trace,
                langfuse_enabled=self.langfuse_tracer is not None and self.langfuse_tracer.client is not None,
                model_name=model_to_use,
                llm_backend=resolved.backend,
                temperature=self.graph_config.temperature,
                top_k=top_k,
                use_hybrid=use_hybrid,
                categories=categories,
                domains=domains,
                max_retrieval_attempts=self.graph_config.max_retrieval_attempts,
                guardrail_threshold=self.graph_config.guardrail_threshold,
            )

            # Create config with CallbackHandler if Langfuse is enabled (v3 SDK)
            config = {"thread_id": f"user_{user_id}_session_{int(time.time())}"}

            # Add CallbackHandler for automatic LLM tracing
            # IMPORTANT: CallbackHandler automatically inherits the current span context
            # Since we're inside start_as_current_span, it will be linked automatically
            if self.langfuse_tracer and trace:
                try:
                    callback_handler = self.langfuse_tracer.get_callback_handler()
                    if callback_handler:
                        config["callbacks"] = [callback_handler]
                        logger.info("✓ CallbackHandler added (will auto-link to current trace)")
                except Exception as e:
                    logger.warning(f"Failed to create CallbackHandler: {e}")

            if on_event is None:
                result = await self.graph.ainvoke(
                    state_input,
                    config=config,
                    context=runtime_context,
                )
            else:
                result = await self._stream_graph(state_input, config, runtime_context, on_event)

            execution_time = time.time() - start_time
            logger.info(f"✓ Graph execution completed in {execution_time:.2f}s")

            # Extract results
            answer = self._extract_answer(result)
            sources = self._extract_sources(result)
            retrieval_attempts = result.get("retrieval_attempts", 0)
            reasoning_steps = self._extract_reasoning_steps(result)
            metadata = result.get("metadata") or {}
            chunks_used = int(metadata.get("chunks_retrieved") or 0)
            citations = citations_from_dicts(metadata.get("citations"))
            if chunks_used == 0 and sources:
                # Fallback when older paths populate sources without chunks_retrieved
                chunks_used = len(sources)

            # Capture trace_id while the span context is still active
            trace_id = None
            if self.langfuse_tracer and self.langfuse_tracer.client:
                trace_id = self.langfuse_tracer.get_trace_id(trace)
                if trace_id:
                    logger.info(f"Langfuse trace_id: {trace_id}")

            # Update trace (cleanup handled by context manager)
            if trace:
                trace.update(
                    output={
                        "answer": answer,
                        "sources_count": len(sources),
                        "chunks_used": chunks_used,
                        "retrieval_attempts": retrieval_attempts,
                        "reasoning_steps": reasoning_steps,
                        "execution_time": execution_time,
                    }
                )
                trace.end()
                self.langfuse_tracer.flush()

            logger.info("=" * 80)
            logger.info("Agentic RAG Request Completed Successfully")
            logger.info(f"Answer length: {len(answer)} characters")
            logger.info(f"Sources found: {len(sources)}")
            logger.info(f"Chunks used: {chunks_used}")
            logger.info(f"Retrieval attempts: {retrieval_attempts}")
            logger.info(f"Execution time: {execution_time:.2f}s")
            logger.info("=" * 80)

            return {
                "query": query,
                "answer": answer,
                "sources": sources,
                "citations": citations,
                "chunks_used": chunks_used,
                "search_mode": "hybrid" if use_hybrid else "bm25",
                "llm_backend": resolved.backend.value,
                "model": model_to_use,
                "reasoning_steps": reasoning_steps,
                "retrieval_attempts": retrieval_attempts,
                "rewritten_query": result.get("rewritten_query"),
                "execution_time": execution_time,
                "guardrail_score": result.get("guardrail_result").score if result.get("guardrail_result") else None,
                "trace_id": trace_id,
            }

        except Exception as e:
            logger.error(f"Error in workflow execution: {str(e)}")
            logger.exception("Full traceback:")

            # Update trace with error (cleanup handled by context manager)
            if trace:
                trace.update(output={"error": str(e)}, level="ERROR")
                trace.end()
                self.langfuse_tracer.flush()

            raise

    async def _stream_graph(self, state_input: dict, config: dict, runtime_context: Context, on_event: EventSink) -> dict:
        """Run the graph streaming, pass steps and answer tokens to ``on_event``, return the final state.

        ``tasks`` reports each node as it starts, ``messages`` the LLM tokens
        tagged with their node, ``values`` the state after each step (the last
        one is the result). Nodes call ``ainvoke``; LangChain streams the model
        anyway when a streaming handler is attached, which ``messages`` does.
        Only ``AIMessageChunk`` pieces are tokens: ``messages`` also sends the
        node's whole message when it returns.
        """
        result: Optional[dict] = None
        async for mode, chunk in self.graph.astream(
            state_input,
            config=config,
            context=runtime_context,
            stream_mode=["tasks", "messages", "values"],
        ):
            if mode == "tasks":
                if "result" not in chunk:
                    on_event({"type": "step", "node": chunk.get("name")})
            elif mode == "messages":
                message, meta = chunk
                if meta.get("langgraph_node") == ANSWER_NODE and isinstance(message, AIMessageChunk):
                    text = _chunk_text(message.content)
                    if text:
                        on_event({"type": "token", "text": text})
            elif mode == "values":
                result = chunk
        if result is None:
            raise RuntimeError("The agent graph finished without a final state")
        return result

    def _extract_answer(self, result: dict) -> str:
        """Extract final answer from graph result."""
        messages = result.get("messages", [])
        if not messages:
            return "No answer generated."

        final_message = messages[-1]
        return final_message.content if hasattr(final_message, "content") else str(final_message)

    def _extract_sources(self, result: dict) -> List[str]:
        """Extract source PDF URLs from graph result (AskResponse contract)."""
        sources: List[str] = []
        seen: set[str] = set()
        relevant_sources = result.get("relevant_sources", [])

        for source in relevant_sources:
            url = None
            if hasattr(source, "url"):
                url = source.url
            elif isinstance(source, dict):
                url = source.get("url")
            elif isinstance(source, str):
                url = source
            if url and url not in seen:
                seen.add(url)
                sources.append(url)

        return sources

    def _extract_reasoning_steps(self, result: dict) -> List[str]:
        """Extract reasoning steps from graph result."""
        steps = []
        retrieval_attempts = result.get("retrieval_attempts", 0)
        guardrail_result = result.get("guardrail_result")
        grading_results = result.get("grading_results", [])

        if guardrail_result:
            steps.append(f"Validated query scope (score: {guardrail_result.score}/100)")

        if retrieval_attempts > 0:
            steps.append(f"Retrieved documents ({retrieval_attempts} attempt(s))")

        if grading_results:
            relevant_count = sum(1 for g in grading_results if g.is_relevant)
            steps.append(f"Graded documents ({relevant_count} relevant)")

        if result.get("rewritten_query"):
            steps.append("Rewritten query for better results")

        steps.append("Generated answer from context")

        return steps

    def get_graph_visualization(self) -> bytes:
        """Get the LangGraph workflow visualization as PNG.

        This method generates a visual representation of the graph workflow
        using mermaid diagram format, then converts it to PNG.

        :returns: PNG image bytes
        :raises ImportError: If required dependencies (pygraphviz/graphviz) are not installed
        :raises Exception: If graph visualization generation fails

        Example:
            >>> service = AgenticRAGService(...)
            >>> png_bytes = service.get_graph_visualization()
            >>> with open("graph.png", "wb") as f:
            ...     f.write(png_bytes)
        """
        try:
            logger.info("Generating graph visualization as PNG")
            png_bytes = self.graph.get_graph().draw_mermaid_png()
            logger.info(f"✓ Generated PNG visualization ({len(png_bytes)} bytes)")
            return png_bytes
        except ImportError as e:
            logger.error(f"Failed to generate visualization - missing dependencies: {e}")
            logger.error("Install with: pip install pygraphviz or apt-get install graphviz")
            raise ImportError(
                "Graph visualization requires pygraphviz. Install with: pip install pygraphviz (requires graphviz system package)"
            ) from e
        except Exception as e:
            logger.error(f"Failed to generate graph visualization: {e}")
            raise

    def get_graph_mermaid(self) -> str:
        """Get the LangGraph workflow as a mermaid diagram string.

        This method generates the graph workflow representation in mermaid
        diagram syntax, which can be rendered in markdown or mermaid viewers.

        :returns: Mermaid diagram syntax as string

        Example:
            >>> service = AgenticRAGService(...)
            >>> mermaid = service.get_graph_mermaid()
            >>> print(mermaid)
            graph TD
                __start__ --> guardrail
                ...
        """
        try:
            logger.info("Generating graph as mermaid diagram")
            mermaid_str = self.graph.get_graph().draw_mermaid()
            logger.info(f"✓ Generated mermaid diagram ({len(mermaid_str)} characters)")
            return mermaid_str
        except Exception as e:
            logger.error(f"Failed to generate mermaid diagram: {e}")
            raise

    def get_graph_ascii(self) -> str:
        """Get ASCII representation of the graph.

        This method generates a simple ASCII art representation of the
        graph structure, useful for quick inspection in terminals.

        :returns: ASCII art representation of the graph

        Example:
            >>> service = AgenticRAGService(...)
            >>> print(service.get_graph_ascii())
        """
        try:
            logger.info("Generating ASCII graph representation")
            ascii_str = self.graph.get_graph().print_ascii()
            logger.info("✓ Generated ASCII graph representation")
            return ascii_str
        except Exception as e:
            logger.error(f"Failed to generate ASCII graph: {e}")
            raise
