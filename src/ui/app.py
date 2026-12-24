from base64 import b64encode
from html import escape
from pathlib import Path

import streamlit as st
from pydantic import ValidationError

from src.service.schemas.auth import Registration
from src.ui.api import Api, ApiError, SessionExpired
from src.ui.pages import forecast, history, models, stats

HERE = Path(__file__).parent
PAGES = {"Прогноз": forecast, "История": history, "Модели": models, "Статистика": stats}


def sign_out() -> None:
    st.session_state.clear()


def authenticate(api: Api) -> None:
    with st.container(key="welcome"):
        cover, panel = st.columns([1.08, 1], gap=None, vertical_alignment="center")
        with cover:
            chart = b64encode((HERE / "chart.svg").read_bytes()).decode("ascii")
            st.html((HERE / "cover.html").read_text(encoding="utf-8").format(chart=chart))
        with panel, st.container(key="credentials"):
            st.html("<h2>Личный кабинет</h2>")
            mode = st.segmented_control(
                "Авторизация",
                ["Вход", "Регистрация"],
                default="Вход",
                required=True,
                label_visibility="collapsed",
                width="stretch",
                key="mode",
            )
            register = mode == "Регистрация"
            if message := st.session_state.pop("expired", None):
                st.warning(message)
            with st.form("register" if register else "login", clear_on_submit=True, border=False):
                name = st.text_input(
                    "Имя пользователя",
                    placeholder="Ваш логин",
                    autocomplete="username",
                    icon=":material/person:",
                ).strip()
                password = st.text_input(
                    "Пароль",
                    type="password",
                    placeholder="Введите пароль",
                    autocomplete="new-password" if register else "current-password",
                    icon=":material/lock:",
                )
                if register:
                    st.caption("Логин до 64 символов без пробелов. Пароль от 8 до 128 символов.")
                submit = st.form_submit_button(
                    "Создать аккаунт" if register else "Войти",
                    type="primary",
                    width="stretch",
                    icon=":material/arrow_forward:",
                    icon_position="right",
                )
            if submit:
                try:
                    if not name or not password:
                        raise ApiError("Введите имя пользователя и пароль.")
                    if register:
                        Registration.model_validate({"username": name, "password": password})
                    st.session_state.token = api.sign_in(name, password, register)
                    st.rerun()
                except ValidationError as error:
                    if error.errors()[0]["loc"] == ("username",):
                        st.error(
                            "Для логина используйте буквы, цифры, точку, дефис или подчёркивание."
                        )
                    else:
                        st.error("Нужно 8–128 символов и хотя бы один символ кроме пробелов.")
                except ApiError as error:
                    st.error(str(error))


def dashboard(api: Api) -> None:
    user = api.me()
    with st.container(key="topbar", horizontal=True, vertical_alignment="center"):
        st.html('<div class="brand"><i></i>Apollo</div>')
        st.html(f'<div class="user">{escape(user.username)} · ID {user.id}</div>', width="content")
        st.button("Выйти", key="logout", icon=":material/logout:", on_click=sign_out)
    page = st.segmented_control(
        "Раздел",
        list(PAGES),
        required=True,
        default="Прогноз",
        label_visibility="collapsed",
        key="nav",
        width="stretch",
    )
    if page != "История":
        st.session_state.pop("confirm", None)
    if isinstance(page, str):
        PAGES[page](api)


def main() -> None:
    st.set_page_config(
        page_title="Apollo · Фьючерсы", page_icon=":material/candlestick_chart:", layout="wide"
    )
    st.html(HERE / "style.css")
    api = Api(st.session_state.get("token"))
    try:
        if api.token:
            dashboard(api)
        else:
            authenticate(api)
    except SessionExpired as error:
        sign_out()
        st.session_state.expired = str(error)
        st.rerun()
    except ApiError as error:
        st.error(str(error))
        st.button("Повторить попытку")
        st.button("Завершить сеанс", on_click=sign_out)


main()
