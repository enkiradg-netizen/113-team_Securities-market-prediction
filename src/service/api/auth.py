from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import OAuth2PasswordRequestForm

from src.service.core.config import Settings, get_settings
from src.service.core.dependencies import get_current_user, get_signing_key, get_users, unauthorized
from src.service.core.errors import UserExistsError
from src.service.core.security import create_access_token
from src.service.schemas.auth import Registration, TokenResponse
from src.service.schemas.user import CurrentUser
from src.service.services.auth import UserStore, authenticate, register_user

router = APIRouter(
    prefix="/auth",
    tags=["auth"],
    responses={503: {"description": "Авторизация не настроена или хранилище недоступно"}},
)


@router.post(
    "/register",
    status_code=201,
    summary="Создать пользователя",
    responses={409: {"description": "Имя пользователя занято"}},
)
def register(data: Registration, users: Annotated[UserStore, Depends(get_users)]) -> CurrentUser:
    try:
        return register_user(users, data)
    except UserExistsError as error:
        raise HTTPException(status_code=409, detail="Имя пользователя занято") from error


@router.post(
    "/token",
    summary="Получить JWT по имени и паролю",
    responses={401: {"description": "Неверное имя или пароль"}},
)
def login(
    response: Response,
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    key: Annotated[str, Depends(get_signing_key)],
    settings: Annotated[Settings, Depends(get_settings)],
    users: Annotated[UserStore, Depends(get_users)],
) -> TokenResponse:
    user = authenticate(users, form.username, form.password)
    if user is None:
        raise unauthorized()
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return TokenResponse(
        access_token=create_access_token(user.id, key, settings.jwt_expire_minutes)
    )


@router.get(
    "/me",
    summary="Получить свой профиль",
    responses={401: {"description": "Токен отсутствует, недействителен или просрочен"}},
)
def me(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
    return user
