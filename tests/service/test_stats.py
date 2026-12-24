import pytest
from sqlalchemy.orm import Session

from src.service.repositories.stats import StatsRepository
from src.service.schemas.user import CurrentUser
from tests.service.conftest import Service

REQUEST = {"model_id": "logreg-v1", "zone_id": "ES-0.8"}


def test_empty_stats(service: Service, users: list[CurrentUser]) -> None:
    response = service.client(users[0]).get("/stats")
    assert response.status_code == 200
    assert response.json() == {
        "calls": 0,
        "errors": 0,
        "p50_ms": None,
        "p95_ms": None,
        "p99_ms": None,
    }


def test_quantiles(service: Service, users: list[CurrentUser], session: Session) -> None:
    stats = StatsRepository(session)
    for duration in range(101):  # от 0 до 100 мс
        stats.add(200 if duration else 404, duration)
    assert service.client(users[0]).get("/stats").json() == {
        "calls": 101,
        "errors": 1,
        "p50_ms": pytest.approx(50),
        "p95_ms": pytest.approx(95),
        "p99_ms": pytest.approx(99),
    }


def test_calls_are_counted_and_survive_history_deletion(
    service: Service, users: list[CurrentUser]
) -> None:
    client = service.client(users[0])
    assert client.post("/forward", json=REQUEST).status_code == 200
    assert client.post("/forward", json={}).status_code == 422
    assert client.get("/history").status_code == 200  # считается только /forward
    assert client.delete("/history").json() == {"deleted": 1}
    stats = service.client(users[1]).get("/stats").json()
    assert (stats["calls"], stats["errors"]) == (2, 1)
    assert 0 < stats["p50_ms"] <= stats["p95_ms"] <= stats["p99_ms"]


def test_calls_without_token_are_not_counted(service: Service, users: list[CurrentUser]) -> None:
    stranger = service.client(None)
    assert stranger.post("/forward", json=REQUEST).status_code == 401
    assert stranger.get("/stats").status_code == 401
    assert service.client(users[0]).get("/stats").json()["calls"] == 0


def test_broken_json_is_422_and_not_counted(service: Service, users: list[CurrentUser]) -> None:
    client = service.client(users[0])
    response = client.post("/forward", content="{", headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert client.get("/stats").json()["calls"] == 0
