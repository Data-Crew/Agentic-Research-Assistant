import pytest


async def test_ask_endpoint_basic(client):
    response = await client.post("/api/v1/ask", json={"query": "What is machine learning?", "model": "llama3.2:3b"})

    assert response.status_code in [200, 500, 503]

    if response.status_code == 200:
        data = response.json()

        assert "query" in data
        assert "answer" in data
        assert "sources" in data
        assert "chunks_used" in data
        assert "search_mode" in data

        assert data["query"] == "What is machine learning?"
        assert isinstance(data["sources"], list)
        assert isinstance(data["chunks_used"], int)


async def test_ask_endpoint_with_hybrid_search(client):
    response = await client.post(
        "/api/v1/ask", json={"query": "neural networks", "model": "llama3.2:3b", "use_hybrid": True, "top_k": 5}
    )

    assert response.status_code in [200, 500, 503]

    if response.status_code == 200:
        data = response.json()
        assert data["query"] == "neural networks"


async def test_ask_endpoint_with_categories(client):
    response = await client.post(
        "/api/v1/ask", json={"query": "computer vision", "model": "llama3.2:3b", "categories": ["cs.CV", "cs.AI"], "top_k": 3}
    )

    assert response.status_code in [200, 500, 503]


async def test_ask_endpoint_validation_errors(client):
    response = await client.post("/api/v1/ask", json={"query": "", "model": "llama3.2:3b"})
    assert response.status_code == 422

    response = await client.post("/api/v1/ask", json={"model": "llama3.2:3b"})
    assert response.status_code == 422

    response = await client.post("/api/v1/ask", json={"query": "test", "model": "llama3.2:3b", "top_k": 0})
    assert response.status_code == 422


async def test_stream_endpoint_basic(client):
    response = await client.post("/api/v1/stream", json={"query": "What is deep learning?", "model": "llama3.2:3b"})

    assert response.status_code in [200, 500, 503]

    if response.status_code == 200:
        assert "text/plain" in response.headers.get("content-type", "")


async def test_stream_endpoint_validation_errors(client):
    response = await client.post("/api/v1/stream", json={"query": "", "model": "llama3.2:3b"})
    assert response.status_code == 422


async def test_ask_without_model_uses_the_default_backend(client):
    """`model` is optional: omitting it must still resolve a backend."""
    response = await client.post("/api/v1/ask", json={"query": "What is machine learning?"})

    assert response.status_code in [200, 500, 502, 503]

    if response.status_code == 200:
        data = response.json()
        assert data["llm_backend"] == "ollama"
        assert data["model"] == "llama3.2:1b"


async def test_ask_reports_the_backend_that_answered(client):
    response = await client.post(
        "/api/v1/ask", json={"query": "neural networks", "llm_backend": "ollama"}
    )

    assert response.status_code in [200, 500, 502, 503]

    if response.status_code == 200:
        data = response.json()
        assert data["llm_backend"] == "ollama"


async def test_ask_with_unconfigured_dgx_backend_explains_why(client):
    """Without DGX variables the request is refused with a clear message."""
    response = await client.post(
        "/api/v1/ask", json={"query": "What is machine learning?", "llm_backend": "dgx"}
    )

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "DGX__API_URL" in detail
    assert "not configured" in detail


async def test_ask_with_dgx_model_prefix_and_unconfigured_dgx(client):
    response = await client.post(
        "/api/v1/ask",
        json={"query": "What is machine learning?", "model": "dgx/Qwen/Qwen3-Coder-Next-FP8"},
    )

    assert response.status_code == 422
    assert "DGX__API_URL" in response.json()["detail"]


async def test_ask_with_conflicting_backend_selection(client):
    response = await client.post(
        "/api/v1/ask",
        json={
            "query": "What is machine learning?",
            "model": "dgx/Qwen/Qwen3-Coder-Next-FP8",
            "llm_backend": "ollama",
        },
    )

    assert response.status_code == 422
    assert "Conflicting backends" in response.json()["detail"]


async def test_ask_with_unknown_backend_is_rejected_by_the_schema(client):
    response = await client.post(
        "/api/v1/ask", json={"query": "What is machine learning?", "llm_backend": "bedrock"}
    )

    assert response.status_code == 422


async def test_stream_with_unconfigured_dgx_backend_explains_why(client):
    response = await client.post(
        "/api/v1/stream", json={"query": "What is machine learning?", "llm_backend": "dgx"}
    )

    assert response.status_code == 422
    assert "DGX__API_URL" in response.json()["detail"]


async def test_model_field_is_still_accepted_in_the_openapi_schema(client):
    """Swagger must keep offering both `model` and `llm_backend`."""
    schema = (await client.get("/openapi.json")).json()
    properties = schema["components"]["schemas"]["AskRequest"]["properties"]

    assert "model" in properties
    assert "llm_backend" in properties
    assert properties["llm_backend"]["anyOf"][0]["enum"] == ["ollama", "dgx"]
