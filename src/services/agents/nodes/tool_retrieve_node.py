"""Custom tool-retrieve node that honors per-request Runtime Context filters."""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List

from langchain_core.messages import ToolMessage
from langgraph.runtime import Runtime
from src.schemas.api.citation import citation_dicts

from ..context import Context
from ..retrieval import (
    documents_to_citations,
    documents_to_source_items,
    format_documents_for_context,
    search_papers_as_documents,
)
from ..state import AgentState

logger = logging.getLogger(__name__)


async def ainvoke_tool_retrieve_step(
    state: AgentState,
    runtime: Runtime[Context],
) -> Dict[str, Any]:
    """Execute retrieve_papers using per-request context (top_k, hybrid, domains, categories).

    Replaces ToolNode so AskRequest filters are applied without recompiling the graph.
    """
    logger.info("NODE: tool_retrieve")
    start_time = time.time()
    ctx = runtime.context

    messages = state.get("messages") or []
    last = messages[-1] if messages else None
    tool_calls = getattr(last, "tool_calls", None) or []

    if not tool_calls:
        logger.warning("tool_retrieve called without tool_calls; returning empty context")
        return {
            "messages": [
                ToolMessage(
                    content="",
                    tool_call_id="retrieve_missing",
                    name="retrieve_papers",
                )
            ],
            "relevant_sources": [],
            "metadata": {**(state.get("metadata") or {}), "chunks_retrieved": 0, "citations": []},
        }

    tool_messages: List[ToolMessage] = []
    all_sources = []
    all_citations = []
    total_chunks = 0

    for call in tool_calls:
        name = call.get("name") if isinstance(call, dict) else getattr(call, "name", "")
        call_id = call.get("id") if isinstance(call, dict) else getattr(call, "id", "retrieve")
        args = call.get("args") if isinstance(call, dict) else getattr(call, "args", {}) or {}
        query = args.get("query") if isinstance(args, dict) else ""

        if name != "retrieve_papers":
            tool_messages.append(
                ToolMessage(
                    content=f"Unsupported tool: {name}",
                    tool_call_id=call_id,
                    name=name or "unknown",
                )
            )
            continue

        documents = await search_papers_as_documents(
            opensearch_client=ctx.opensearch_client,
            embeddings_client=ctx.embeddings_client,
            query=query or "",
            top_k=ctx.top_k,
            use_hybrid=ctx.use_hybrid,
            categories=ctx.categories,
            domains=ctx.domains,
        )
        total_chunks += len(documents)
        all_sources.extend(documents_to_source_items(documents))
        # One citation per chunk; unlike sources these are not deduped by document
        all_citations.extend(documents_to_citations(documents))
        tool_messages.append(
            ToolMessage(
                content=format_documents_for_context(documents),
                tool_call_id=call_id,
                name="retrieve_papers",
            )
        )

    # Deduplicate sources by arxiv_id while preserving order
    deduped = []
    seen = set()
    for src in all_sources:
        if src.arxiv_id in seen:
            continue
        seen.add(src.arxiv_id)
        deduped.append(src)

    elapsed_ms = (time.time() - start_time) * 1000
    logger.info("tool_retrieve done chunks=%s sources=%s (%.0fms)", total_chunks, len(deduped), elapsed_ms)

    metadata = dict(state.get("metadata") or {})
    metadata["chunks_retrieved"] = total_chunks
    # Carried on the existing metadata channel so the graph schema is untouched.
    # A rewrite loop re-runs this node, so these always describe the retrieval
    # the answer was actually written from.
    metadata["citations"] = citation_dicts(all_citations)

    return {
        "messages": tool_messages,
        "relevant_sources": deduped,
        "metadata": metadata,
    }
