import pytest
from fastapi.testclient import TestClient

from src.service.db.session import get_engine
from src.service.schemas.user import CurrentUser
from tests.service.conftest import Service


def predict(client: TestClient, zone_id: str, model_id: str = "logreg-v1") -> None:
    response = client.post("/forward", json={"model_id": model_id, "zone_id": zone_id})
    assert response.status_code == 200


def zones(client: TestClient, query: str = "") -> list[str]:
    response = client.get(f"/history{query}")
    assert response.status_code == 200
    return [item["zone_id"] for item in response.json()["items"]]


def test_forward_result_is_in_history(service: Service, users: list[CurrentUser]) -> None:
    client = service.client(users[0])
    answer = client.post("/forward", json={"model_id": "logreg-v1", "zone_id": "ES-0.8"}).json()
    page = client.get("/history").json()
    assert (page["total"], page["limit"], page["offset"]) == (1, 20, 0)
    item = page["items"][0]
    assert item.pop("id") == 1
    assert item.pop("created_at")
    assert item == answer


def test_history_survives_restart(service: Service, users: list[CurrentUser]) -> None:
    predict(service.client(users[0]), "ES-0.8")
    get_engine(service.database_url).dispose()  # следующий запрос откроет новое соединение
    assert zones(service.client(users[0])) == ["ES-0.8"]


def test_users_see_and_delete_only_their_records(
    service: Service, users: list[CurrentUser]
) -> None:
    anna, boris = (service.client(user) for user in users)
    predict(anna, "ES-0.8")
    predict(anna, "ES-0.7")
    predict(boris, "CL-0.2")
    assert zones(anna) == ["ES-0.7", "ES-0.8"]
    assert zones(boris) == ["CL-0.2"]

    assert anna.delete("/history").json() == {"deleted": 2}
    assert zones(service.client(users[0])) == []
    assert zones(service.client(users[1])) == ["CL-0.2"]
    assert anna.delete("/history").json() == {"deleted": 0}


@pytest.mark.parametrize("query", ["model_id=logreg-v1", "limit=1", "unknown=", "symbol"])
def test_delete_with_parameters_is_422_and_keeps_records(
    service: Service, users: list[CurrentUser], query: str
) -> None:
    client = service.client(users[0])
    predict(client, "ES-0.8", model_id="logreg-v1")
    predict(client, "CL-0.2", model_id="boosting-v1")
    assert client.delete(f"/history?{query}").status_code == 422
    assert zones(client) == ["CL-0.2", "ES-0.8"]


def test_pages_have_no_gaps_or_repeats(service: Service, users: list[CurrentUser]) -> None:
    client = service.client(users[0])
    for number in range(5):
        predict(client, f"ES-0.{number}")
        predict(client, f"CL-0.{number}")  # не подходит под фильтр
    pages = [zones(client, f"?symbol=ES&limit=2&offset={offset}") for offset in (0, 2, 4, 6)]
    assert pages == [["ES-0.4", "ES-0.3"], ["ES-0.2", "ES-0.1"], ["ES-0.0"], []]
    assert client.get("/history?symbol=ES&limit=2").json()["total"] == 5


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("?model_id=boosting-v1", ["CL-0.9"]),
        ("?symbol=ES", ["ES-0.2", "ES-0.8"]),
        ("?direction=long", ["CL-0.9", "ES-0.8"]),
        ("?symbol=ES&direction=short", ["ES-0.2"]),
        ("?symbol=NQ", []),
    ],
)
def test_filters(
    service: Service, users: list[CurrentUser], query: str, expected: list[str]
) -> None:
    client = service.client(users[0])
    predict(client, "ES-0.8")
    predict(client, "ES-0.2")
    predict(client, "CL-0.9", model_id="boosting-v1")
    assert zones(client, query) == expected


@pytest.mark.parametrize(
    "query",
    ["limit=0", "limit=-1", "limit=101", "offset=-1", f"offset={2**63}"]
    + ["direction=up", "symbol=", "symbol=%00", "unknown=1"],
)
def test_wrong_parameters_are_422(service: Service, users: list[CurrentUser], query: str) -> None:
    assert service.client(users[0]).get(f"/history?{query}").status_code == 422


def test_without_token_data_is_not_changed(service: Service, users: list[CurrentUser]) -> None:
    predict(service.client(users[0]), "ES-0.8")
    stranger = service.client(None)
    for response in (
        stranger.get("/history"),
        stranger.delete("/history"),
        stranger.post("/forward", json={"model_id": "logreg-v1", "zone_id": "ES-0.1"}),
    ):
        assert response.status_code == 401
    assert zones(service.client(users[0])) == ["ES-0.8"]


def test_unavailable_database_is_503(users: list[CurrentUser]) -> None:
    client = Service("postgresql+psycopg://nobody:secret@127.0.0.1:1/none").client(users[0])
    for response in (
        client.get("/history"),
        client.post("/forward", json={"model_id": "logreg-v1", "zone_id": "ES-0.8"}),
    ):
        assert response.status_code == 503
        assert "secret" not in response.text
