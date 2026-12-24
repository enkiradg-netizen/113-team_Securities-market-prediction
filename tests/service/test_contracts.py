import pytest
from pydantic import ValidationError

from src.service.schemas.prediction import PredictionRequest, PredictionResult


def test_prediction_request_trims_identifiers() -> None:
    request = PredictionRequest(model_id=" logreg-v1 ", zone_id="ZC-202609291200 ")
    assert request.model_id == "logreg-v1"
    assert request.zone_id == "ZC-202609291200"


@pytest.mark.parametrize("field", ["model_id", "zone_id"])
def test_empty_identifier_is_rejected(field: str) -> None:
    payload = {"model_id": "logreg-v1", "zone_id": "ZC-202609291200", field: "  "}
    with pytest.raises(ValidationError):
        PredictionRequest.model_validate(payload)


@pytest.mark.parametrize("field", ["target", "exit_time", "user_id"])
def test_only_identifiers_are_accepted(field: str) -> None:
    with pytest.raises(ValidationError):
        PredictionRequest.model_validate(
            {"model_id": "logreg-v1", "zone_id": "ZC-202609291200", field: 1}
        )


@pytest.mark.parametrize("probability", [-0.01, 1.01, float("nan")])
def test_probability_must_be_in_unit_interval(probability: float) -> None:
    with pytest.raises(ValidationError):
        PredictionResult(
            model_id="logreg-v1",
            zone_id="ZC-202609291200",
            symbol="ZC",
            direction="long",
            probability_long=probability,
        )
