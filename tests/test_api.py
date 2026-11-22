from app.config import DISCLAIMER


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["chunks"] > 0


def test_query_in_scope_has_citations_and_disclaimer(client):
    r = client.post("/query", json={"question": "Can a customer ask for access to their personal information?"})
    assert r.status_code == 200
    body = r.json()
    assert body["in_scope"] is True
    assert body["disclaimer"] == DISCLAIMER
    assert body["sources"], "every in-scope answer must cite sources"
    assert body["sources"][0]["domain"] == "privacy"


def test_query_out_of_scope_refuses(client):
    r = client.post("/query", json={"question": "zebra quantum volcano telescope"})
    assert r.status_code == 200
    body = r.json()
    assert body["in_scope"] is False
    assert body["sources"] == []
    assert body["disclaimer"] == DISCLAIMER


def test_validation_rejects_empty(client):
    assert client.post("/query", json={"question": ""}).status_code == 422


def test_openapi_spec_published(client):
    spec = client.get("/openapi.json").json()
    assert spec["openapi"].startswith("3.")
    assert "/query" in spec["paths"] and "/health" in spec["paths"]
