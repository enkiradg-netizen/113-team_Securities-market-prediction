"""HTTP-клиент без общего хранилища токенов или пользовательских данных."""

import os
from dataclasses import dataclass, field

import requests
from pydantic import BaseModel, ValidationError

from src.service.schemas.auth import TokenResponse
from src.service.schemas.history import DeletedHistory, HistoryFilter, HistoryPage
from src.service.schemas.prediction import PredictionRequest, PredictionResult
from src.service.schemas.stats import Stats
from src.service.schemas.system import HealthResponse, ServiceInfo
from src.service.schemas.user import CurrentUser


class ApiError(Exception):
    """Сообщение, которое можно показать пользователю."""


class SessionExpired(ApiError):
    pass


@dataclass
class Api:
    token: str | None = field(default=None, repr=False)

    def _call[T: BaseModel](
        self,
        path: str,
        schema: type[T],
        method: str = "GET",
        *,
        data: dict[str, str] | None = None,
        payload: dict[str, object] | None = None,
        params: dict[str, str | int] | None = None,
    ) -> T:
        url = os.environ.get("APOLLO_API_URL", "http://127.0.0.1:8000").rstrip("/")
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        try:
            response = requests.request(
                method,
                url + path,
                headers=headers,
                data=data,
                json=payload,
                params=params,
                timeout=(3, 30),
                allow_redirects=False,
            )
        except requests.RequestException:
            raise ApiError("Нет ответа от API. Проверьте подключение к сервису.") from None

        match response.status_code:
            case 200 | 201:
                try:
                    return schema.model_validate_json(response.content)
                except ValidationError:
                    raise ApiError("Получен неожиданный ответ сервиса.") from None
            case 401 if self.token:
                raise SessionExpired("Сессия истекла. Войдите снова.")
            case 401:
                raise ApiError("Неверное имя пользователя или пароль.")
            case 409:
                raise ApiError("Имя уже занято. Войдите или выберите другое имя.")
            case 404:
                raise ApiError("Модель или зона недоступна. Выберите другую.")
            case 422:
                raise ApiError("Проверьте введённые данные.")
            case _:
                raise ApiError("Сервис временно недоступен. Повторите попытку позже.")

    def sign_in(self, username: str, password: str, register: bool) -> str:
        if register:
            self._call(
                "/auth/register",
                CurrentUser,
                "POST",
                payload={"username": username, "password": password},
            )
        return self._call(
            "/auth/token", TokenResponse, "POST", data={"username": username, "password": password}
        ).access_token

    def me(self) -> CurrentUser:
        return self._call("/auth/me", CurrentUser)

    def info(self) -> ServiceInfo:
        return self._call("/info", ServiceInfo)

    def health(self) -> HealthResponse:
        return self._call("/health", HealthResponse)

    def predict(self, model: str, zone: str) -> PredictionResult:
        request = PredictionRequest(model_id=model, zone_id=zone)
        return self._call("/forward", PredictionResult, "POST", payload=request.model_dump())

    def history(self, query: HistoryFilter) -> HistoryPage:
        return self._call("/history", HistoryPage, params=query.model_dump(exclude_none=True))

    def clear_history(self) -> int:
        return self._call("/history", DeletedHistory, "DELETE").deleted

    def stats(self) -> Stats:
        return self._call("/stats", Stats)
