from html import escape
from pathlib import Path
from typing import Literal

import pandas as pd
import streamlit as st

from src.service.schemas.history import HistoryFilter, HistoryPage
from src.service.schemas.prediction import PredictionResult
from src.ui.api import Api, ApiError
from src.ui.chart import show_chart

ZONES = Path(__file__).resolve().parents[2] / "artifacts/zones.parquet"
DIRECTIONS: dict[Literal["long", "short"], str] = {"long": "Вверх", "short": "Вниз"}


@st.cache_data(show_spinner=False)
def catalog() -> dict[str, list[str]]:
    """Общий статический каталог. Прогнозы и история запрашиваются только у API."""
    zones = pd.read_parquet(ZONES, columns=["symbol", "zone_id", "formed_time"])
    zones = zones.sort_values("formed_time", ascending=False)
    return {str(k): group["zone_id"].tolist() for k, group in zones.groupby("symbol")}


def table(page: HistoryPage) -> None:
    if not page.items:
        st.caption("Пока нет прогнозов по выбранным условиям.")
        return
    rows = [
        {
            "Дата, UTC": item.created_at.strftime("%d.%m.%Y %H:%M"),
            "Фьючерс": item.symbol,
            "Зона": item.zone_id,
            "Модель": item.model_id,
            "Направление": DIRECTIONS[item.direction],
            "Вероятность роста": f"{item.probability_long:.1%}",
        }
        for item in page.items
    ]
    st.dataframe(rows, hide_index=True, width="stretch")


def show_prediction(result: PredictionResult) -> None:
    up = result.probability_long
    rising = result.direction == "long"
    probability = up if rising else 1 - up
    st.html(f"""
        <div class="result {"up" if rising else "down"}">
            <div class="eyebrow">ПРОГНОЗ МОДЕЛИ</div>
            <div class="outcome">{"↗ Вверх" if rising else "↘ Вниз"}</div>
            <div class="percent">{probability:.1%}</div>
            <div class="bar"><span style="width:{up:.3%}"></span></div>
            <div class="labels"><b>Вверх {up:.1%}</b><b>Вниз {1 - up:.1%}</b></div>
            <div class="reference">{escape(result.zone_id)} &nbsp;·&nbsp;
             {escape(result.model_id)}</div>
        </div>""")


def forecast(api: Api) -> None:
    st.title("Прогноз выхода из консолидации")
    st.caption("Модель оценивает направление выхода цены из диапазона на часовом графике.")
    info = api.info().models
    choices = {m.model_id: m.name for m in info.models}
    zones = catalog()
    left, right = st.columns([1.1, 1], gap="medium")
    with left, st.container(border=True, key="controls"):
        model = st.selectbox("Модель", list(choices), format_func=choices.__getitem__)
        symbols = sorted(zones)
        symbol = st.selectbox("Фьючерс", symbols, index=symbols.index("CL") if "CL" in zones else 0)
        options = zones[symbol]
        example = "CL-202608302200"
        zone = st.selectbox(
            "Зона консолидации",
            options,
            index=options.index(example) if example in options else 0,
            help="Доступны зоны из тестовой выборки. Можно искать по ID.",
        )
        if st.button(
            "Получить прогноз",
            key="predict",
            type="primary",
            icon=":material/trending_up:",
            width="stretch",
        ):
            with st.spinner("Считаем прогноз…"):
                st.session_state.prediction = api.predict(model, zone)
    with right:
        result = st.session_state.get("prediction")
        if result and (result.model_id, result.zone_id) == (model, zone):
            show_prediction(result)
        else:
            st.html("""
                <div class="result empty">
                    <div class="eyebrow">ПРОГНОЗ МОДЕЛИ</div>
                    <div class="placeholder">↗ &nbsp; ↘</div>
                    <h3>Вверх или вниз?</h3>
                    <p>Выберите параметры и нажмите «Получить прогноз».
                    Результат сохранится в вашей истории.</p>
                </div>""")
    with st.container(border=True, key="candles"):
        show_chart(symbol, zone)
    st.caption("Расчёт на исторических данных. Не является инвестиционной рекомендацией.")
    with st.container(border=True, key="recent"):
        st.subheader("Последние прогнозы")
        latest = api.history(HistoryFilter(limit=5))
        if latest.items:
            table(latest)
        else:
            st.caption("Здесь появятся пять последних прогнозов.")


def change_page(delta: int) -> None:
    st.session_state.page += delta


def history(api: Api) -> None:
    st.title("Моя история")
    st.caption("Здесь видны только ваши прогнозы. Время указано в UTC.")
    with st.container(border=True, key="history"):
        a, b, c, d = st.columns(4)
        models = [m.model_id for m in api.info().models.models]
        model = a.selectbox("Модель", models, index=None, placeholder="Все модели")
        symbol = b.selectbox("Фьючерс", sorted(catalog()), index=None, placeholder="Все фьючерсы")
        direction = c.selectbox("Направление", ["Оба", "Вверх", "Вниз"])
        limit = d.selectbox("На странице", [10, 25, 50, 100])
        filters = HistoryFilter(
            model_id=model,
            symbol=symbol,
            limit=limit,
            direction=next((k for k, v in DIRECTIONS.items() if v == direction), None),
        )
        if st.session_state.get("filters") != filters:
            st.session_state.filters = filters
            st.session_state.page = 0
        offset = st.session_state.page * limit
        page = api.history(filters.model_copy(update={"offset": offset}))
        if not page.items and offset:
            st.session_state.page = 0
            st.rerun()
        table(page)
        with st.container(horizontal=True, vertical_alignment="center"):
            st.caption(f"Всего прогнозов по фильтрам · {page.total}")
            if page.total > limit:
                st.button("Назад", disabled=not offset, on_click=change_page, args=(-1,))
                st.button(
                    "Далее", disabled=offset + limit >= page.total, on_click=change_page, args=(1,)
                )
    if notice := st.session_state.pop("deleted", None):
        st.success(f"Удалено прогнозов — {notice}")
    if st.session_state.get("confirm"):
        st.warning("Удалить все ваши прогнозы, включая скрытые фильтрами? Это действие необратимо.")
        with st.container(horizontal=True):
            if st.button("Удалить всё", key="confirm_clear", type="primary"):
                deleted = api.clear_history()
                st.session_state.pop("prediction", None)
                st.session_state.update(confirm=False, page=0, deleted=deleted)
                st.rerun()
            if st.button("Отмена"):
                st.session_state.confirm = False
                st.rerun()
    elif page.total and st.button("Очистить историю", icon=":material/delete:", key="clear"):
        st.session_state.confirm = True
        st.rerun()


def models(api: Api) -> None:
    service = api.info()
    st.title("Модели")
    st.caption(service.description)
    info = service.models
    for index, model in enumerate(info.models):
        with st.container(border=True, key=f"model{index}"):
            st.subheader(model.name)
            st.caption(model.model_id)
            a, b, c = st.columns(3)
            a.metric("ROC-AUC", f"{model.roc_auc:.4f}")
            b.metric("Log loss", f"{model.log_loss:.4f}")
            c.metric("Признаки", model.features)
    st.write(
        f"Для сравнения, ROC-AUC базового правила — {info.rule_roc_auc:.4f}. "
        "Чем выше ROC-AUC и ниже Log loss, тем лучше результат."
    )
    for label, period in (("Обучение", info.train), ("Тест", info.test)):
        st.caption(
            f"{label} · {period.first_day:%d.%m.%Y} — {period.last_day:%d.%m.%Y}"
            f" · {period.zones} зон"
        )


def stats(api: Api) -> None:
    st.title("Статистика сервиса")
    st.caption("Общие показатели запросов на прогноз для всех пользователей.")
    with st.container(horizontal=True, vertical_alignment="center"):
        try:
            api.health()
            st.success("Сервис готов к работе")
        except ApiError:
            st.warning("Сервис не готов к работе")
        st.button("Обновить", icon=":material/refresh:")
    summary = api.stats()
    a, b = st.columns(2)
    a.metric("Запросы на прогноз", summary.calls, border=True)
    b.metric("Ошибки", summary.errors, border=True)
    with st.container(border=True, key="times"):
        st.subheader("Время ответа")
        for col, label, value in zip(
            st.columns(3),
            ["Медиана · p50", "p95", "p99"],
            [summary.p50_ms, summary.p95_ms, summary.p99_ms],
            strict=True,
        ):
            col.metric(label, "—" if value is None else f"{value:.1f} мс")
        st.caption("Например, 95% запросов заняли не больше времени, чем указано в p95.")
