"""Generation backends: local Ollama (default) and the remote DGX node.

Only the pure selector pieces are re-exported here. Clients and factories are
imported from their own modules (``src.services.llm.dgx_client``,
``src.services.llm.factory``, ``src.services.llm.registry``) so importing this
package never pulls in a backend the deployment does not use.
"""

from .backends import (
    LLMBackend,
    LLMTarget,
    default_model_for,
    parse_backend,
    resolve_llm_target,
    split_model_prefix,
)
from .base import LLMClient, build_plain_rag_payload

__all__ = [
    "LLMBackend",
    "LLMClient",
    "LLMTarget",
    "build_plain_rag_payload",
    "default_model_for",
    "parse_backend",
    "resolve_llm_target",
    "split_model_prefix",
]
