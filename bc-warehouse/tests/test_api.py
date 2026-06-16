"""HTTP surface tests: the skeleton is alive and the contract route exists."""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_returns_200():
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "bc-warehouse"
    assert "version" in body


def test_get_article_reports_501_without_persistence_wired():
    # In the test environment no WAREHOUSE_DB_* env is set, so the repository is
    # never wired and the route reports 501. Wired against warehouse-db it serves.
    response = client.get("/articles/42")
    assert response.status_code == 501
    assert "persistence" in response.json()["detail"].lower()


def test_write_routes_are_declared_in_openapi():
    paths = client.get("/openapi.json").json()["paths"]
    assert "/articles/{article_id}/quantity" in paths
    assert "/articles/{article_id}/decrement" in paths
    assert "/articles/{article_id}/variants/{variant_id}/restock" in paths


def test_contract_shape_is_declared_in_openapi():
    schema = client.get("/openapi.json").json()
    article = schema["components"]["schemas"]["ArticleResponse"]
    assert set(article["properties"]) == {
        "id", "sku", "name", "price", "quantity", "stock_status", "variants",
    }


def test_unknown_route_is_404():
    assert client.get("/nope").status_code == 404
