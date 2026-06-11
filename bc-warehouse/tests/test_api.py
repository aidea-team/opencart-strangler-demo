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


def test_get_article_route_exists_but_is_not_implemented():
    response = client.get("/articles/42")
    assert response.status_code == 501
    assert "Block 4" in response.json()["detail"]


def test_contract_shape_is_declared_in_openapi():
    schema = client.get("/openapi.json").json()
    article = schema["components"]["schemas"]["ArticleResponse"]
    assert set(article["properties"]) == {
        "id", "sku", "name", "price", "quantity", "stock_status", "variants",
    }


def test_unknown_route_is_404():
    assert client.get("/nope").status_code == 404
