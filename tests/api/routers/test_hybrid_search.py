import pytest


async def test_search_endpoint_basic(client):
    response = await client.post("/api/v1/hybrid-search/", json={"query": "neural networks", "size": 5})

    assert response.status_code == 200
    data = response.json()

    assert "query" in data
    assert "total" in data
    assert "hits" in data
    assert "size" in data
    assert "from" in data

    assert data["query"] == "neural networks"
    assert isinstance(data["total"], int)
    assert isinstance(data["hits"], list)


async def test_search_endpoint_with_latest_papers(client):
    response = await client.post(
        "/api/v1/hybrid-search/", json={"query": "machine learning", "size": 3, "latest_papers": True, "use_hybrid": False}
    )

    assert response.status_code == 200
    data = response.json()

    assert data["query"] == "machine learning"


async def test_search_endpoint_with_categories(client):
    response = await client.post(
        "/api/v1/hybrid-search/",
        json={"query": "deep learning", "size": 5, "categories": ["cs.AI", "cs.LG"], "latest_papers": False, "use_hybrid": False},
    )

    assert response.status_code == 200
    data = response.json()

    assert data["query"] == "deep learning"


async def test_search_endpoint_with_domains(client):
    response = await client.post(
        "/api/v1/hybrid-search/",
        json={
            "query": "synthetic population",
            "size": 5,
            "domains": ["synthetic-population"],
            "use_hybrid": False,
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["query"] == "synthetic population"


async def test_search_endpoint_validation_errors(client):
    response = await client.post("/api/v1/hybrid-search/", json={"query": ""})
    assert response.status_code == 422

    response = await client.post("/api/v1/hybrid-search/", json={"query": "test", "size": 0})
    assert response.status_code == 422

    response = await client.post("/api/v1/hybrid-search/", json={"size": 10})
    assert response.status_code == 422


async def test_search_endpoint_pagination(client):
    response = await client.post("/api/v1/hybrid-search/", json={"query": "artificial intelligence", "size": 5, "from": 10})

    assert response.status_code == 200
    data = response.json()

    assert data["query"] == "artificial intelligence"


async def test_search_endpoint_all_parameters(client):
    response = await client.post(
        "/api/v1/hybrid-search/",
        json={
            "query": "transformers attention mechanism",
            "size": 8,
            "from": 5,
            "categories": ["cs.AI"],
            "latest_papers": True,
            "use_hybrid": False,
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert data["query"] == "transformers attention mechanism"
    assert isinstance(data["total"], int)
    assert isinstance(data["hits"], list)

    for hit in data["hits"]:
        assert "arxiv_id" in hit
        assert "title" in hit
        assert "score" in hit


def test_hit_exposes_section_pages_and_snippet():
    """A hybrid-search hit must be citable on its own."""
    from unittest.mock import AsyncMock, MagicMock, Mock

    from fastapi.testclient import TestClient
    from src import dependencies
    from src.main import app

    opensearch = MagicMock()
    opensearch.health_check = Mock(return_value=True)
    opensearch.search_unified = Mock(
        return_value={
            "hits": [
                {
                    "arxiv_id": "p596",
                    "title": "Publication 596",
                    "chunk_text": "You must meet the rules to claim the credit.",
                    "chunk_id": "c1",
                    "section_title": "Who Qualifies",
                    "page_start": 7,
                    "page_end": 8,
                    "pdf_url": "https://example.test/p596.pdf",
                    "score": 1.5,
                }
            ],
            "total": 1,
        }
    )
    embeddings = MagicMock()
    embeddings.embed_query = AsyncMock(return_value=[0.1] * 1024)

    app.dependency_overrides.update(
        {
            dependencies.get_opensearch_client: lambda: opensearch,
            dependencies.get_embeddings_service: lambda: embeddings,
        }
    )
    try:
        response = TestClient(app).post("/api/v1/hybrid-search/", json={"query": "who qualifies", "size": 1})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    hit = response.json()["hits"][0]

    assert hit["arxiv_id"] == "p596"
    assert hit["section"] == "Who Qualifies"
    assert hit["page_start"] == 7
    assert hit["page_end"] == 8
    assert hit["snippet"].startswith("You must meet the rules")
    assert hit["pdf_url"] == "https://example.test/p596.pdf"
    assert hit["score"] == pytest.approx(1.5)
    # deprecated alias still populated for existing clients
    assert hit["section_name"] == "Who Qualifies"
