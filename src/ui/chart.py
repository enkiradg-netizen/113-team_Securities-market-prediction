"""Часовые свечи фьючерса и границы выбранной консолидации."""

from pathlib import Path

import pandas as pd
import streamlit as st

CHARTS = Path(__file__).resolve().parents[2] / "artifacts/charts.parquet"
PRICES = {"open": "Открытие", "high": "Максимум", "low": "Минимум", "close": "Закрытие"}


@st.cache_data(show_spinner=False, max_entries=128)
def candles(zone_id: str) -> pd.DataFrame:
    return pd.read_parquet(CHARTS, filters=[("zone_id", "=", zone_id)])


def show_chart(symbol: str, zone_id: str) -> None:
    try:
        bars = candles(zone_id)
    except OSError:
        bars = pd.DataFrame()
    if bars.empty:
        st.caption("Для этой зоны нет часовых свечей. Прогноз по-прежнему доступен.")
        return

    last = bars.iloc[-1]
    precision = 8 if last.close < 0.1 else 5 if last.close < 10 else 3
    lo, hi = f"{last.box_lo:.{precision}f}", f"{last.box_hi:.{precision}f}"
    st.subheader(f"{symbol} · Часовые свечи")
    st.caption(
        f"Зона консолидации {lo} – {hi}  ·  "
        f"{last.p1_time:%d.%m.%Y %H:%M} — {last.time:%d.%m.%Y %H:%M} UTC"
    )

    # Порядковая ось убирает паузы между сессиями. Время в браузере остаётся в UTC.
    bars["hour"] = bars["time"].dt.strftime("%d.%m %H:%M")
    bars["start"] = bars["time"] == last.p1_time
    bars["end"] = bars["hour"].iloc[-1]
    # Без явного порядка Vega-Lite выносит начало и конец прямоугольника влево.
    hours = {
        "field": "hour",
        "type": "ordinal",
        "scale": {"domain": bars["hour"].tolist(), "paddingInner": 0.3},
        "axis": {"labelAngle": 0, "labelOverlap": "greedy", "labelSeparation": 20, "title": None},
    }
    price = {"type": "quantitative", "scale": {"zero": False}, "title": None}
    color = {
        "condition": {"test": "datum.close >= datum.open", "value": "#008574"},
        "value": "#D65346",
    }
    band = {
        "transform": [{"filter": "datum.start"}],
        "mark": {
            "type": "rect",
            "fill": "#377BDD",
            "fillOpacity": 0.12,
            "stroke": "#3875C1",
            "strokeDash": [5, 3],
        },
        "encoding": {
            "x2": {"field": "end"},
            "y": {**price, "field": "box_lo"},
            "y2": {"field": "box_hi"},
        },
    }
    wick = {
        "mark": "rule",
        "encoding": {"color": color, "y": {**price, "field": "low"}, "y2": {"field": "high"}},
    }
    body = {
        "mark": {"type": "bar", "minBandSize": 1},
        "encoding": {"color": color, "y": {**price, "field": "open"}, "y2": {"field": "close"}},
    }
    hover = {
        "mark": {"type": "rect", "opacity": 0},
        "encoding": {
            "tooltip": [
                {"field": "hour", "type": "ordinal", "title": "Час, UTC"},
                *[
                    {
                        "field": key,
                        "title": name,
                        "type": "quantitative",
                        "format": f".{precision}f",
                    }
                    for key, name in PRICES.items()
                ],
            ]
        },
    }
    st.vega_lite_chart(
        bars.drop(columns=["time", "p1_time"]),
        {
            "background": "white",
            "encoding": {"x": hours},
            "layer": [band, wick, body, hover],
        },
        width="stretch",
        height=320,
        alt=f"Часовые свечи {symbol}, зона {zone_id} от {lo} до {hi} на момент формирования",
    )
