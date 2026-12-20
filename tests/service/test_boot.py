from fastapi.testclient import TestClient

from src.service.main import create_app


def test_docs_without_external_services() -> None:
    with TestClient(create_app()) as client:
        assert client.get("/docs").status_code == 200
        schema = client.get("/openapi.json")
        assert schema.status_code == 200
        assert schema.json()["info"]["title"]
