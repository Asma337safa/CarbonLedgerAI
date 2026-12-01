"""Graphiques Plotly avec une mise en forme homogène."""

from __future__ import annotations

import plotly.graph_objects as go

from carbonledger.config import COLORS, PLOTLY_COLORWAY


def _layout(fig: go.Figure, title: str, height: int = 340, show_legend: bool = False) -> go.Figure:
    fig.update_layout(
        title={"text": title, "font": {"size": 15, "color": COLORS["navy"]}, "x": 0.01, "xanchor": "left"},
        height=height,
        margin={"l": 10, "r": 16, "t": 52, "b": 10},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"family": "Inter, Segoe UI, Arial, sans-serif", "size": 12, "color": COLORS["text"]},
        colorway=PLOTLY_COLORWAY,
        showlegend=show_legend,
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0},
        hoverlabel={"bgcolor": "#ffffff", "font_size": 12, "bordercolor": COLORS["grey_border"]},
    )
    fig.update_xaxes(showgrid=False, linecolor=COLORS["grey_border"], tickfont={"size": 11})
    fig.update_yaxes(
        gridcolor="#E9EEED", zeroline=False, linecolor=COLORS["grey_border"], tickfont={"size": 11}
    )
    return fig


def bar_chart(
    labels: list,
    values: list,
    title: str,
    *,
    color: str = COLORS["green"],
    horizontal: bool = False,
    value_suffix: str = "",
    height: int = 340,
    colors: list | None = None,
) -> go.Figure | None:
    if not labels or not values:
        return None
    if horizontal:
        fig = go.Figure(
            go.Bar(
                x=values,
                y=labels,
                orientation="h",
                marker_color=colors or color,
                text=[f"{value:,.0f}{value_suffix}".replace(",", " ") for value in values],
                textposition="outside",
                cliponaxis=False,
                hovertemplate="%{y}<br>%{x:,.2f}" + value_suffix + "<extra></extra>",
            )
        )
        fig.update_yaxes(autorange="reversed")
        fig.update_xaxes(showgrid=True, gridcolor="#E9EEED")
    else:
        fig = go.Figure(
            go.Bar(
                x=labels,
                y=values,
                marker_color=colors or color,
                text=[f"{value:,.0f}{value_suffix}".replace(",", " ") for value in values],
                textposition="outside",
                cliponaxis=False,
                hovertemplate="%{x}<br>%{y:,.2f}" + value_suffix + "<extra></extra>",
            )
        )
    _layout(fig, title, height=height)
    fig.update_layout(bargap=0.35)
    return fig


def line_chart(
    x: list,
    y: list,
    title: str,
    *,
    color: str = COLORS["green"],
    fill: bool = True,
    height: int = 340,
    suffix: str = "",
) -> go.Figure | None:
    if not x or not y:
        return None
    fig = go.Figure(
        go.Scatter(
            x=x,
            y=y,
            mode="lines+markers",
            line={"color": color, "width": 2.5},
            marker={"size": 6, "color": color},
            fill="tozeroy" if fill else None,
            fillcolor=_rgba(color, 0.10) if fill else None,
            hovertemplate="%{x}<br>%{y:,.2f}" + suffix + "<extra></extra>",
        )
    )
    _layout(fig, title, height=height)
    return fig


def multi_line_chart(
    x: list, series: dict[str, list[float]], title: str, *, height: int = 340, suffix: str = ""
) -> go.Figure | None:
    if not x or not series:
        return None
    fig = go.Figure()
    for name, values in series.items():
        fig.add_trace(
            go.Scatter(
                x=x,
                y=values,
                mode="lines+markers",
                name=name,
                line={"width": 2.2},
                hovertemplate="%{x}<br>" + name + " : %{y:,.2f}" + suffix + "<extra></extra>",
            )
        )
    _layout(fig, title, height=height, show_legend=True)
    return fig


def pie_chart(labels: list, values: list, title: str, *, height: int = 340) -> go.Figure | None:
    if not labels or not values or sum(values) <= 0:
        return None
    fig = go.Figure(
        go.Pie(
            labels=labels,
            values=values,
            hole=0.52,
            marker={"colors": PLOTLY_COLORWAY, "line": {"color": "#ffffff", "width": 2}},
            textinfo="percent",
            hovertemplate="%{label}<br>%{value:,.2f} (%{percent})<extra></extra>",
            sort=True,
        )
    )
    _layout(fig, title, height=height, show_legend=True)
    fig.update_layout(legend={"orientation": "v", "y": 0.5, "x": 1.02})
    fig.update_layout(margin={"l": 10, "r": 10, "t": 52, "b": 10})
    return fig


def grouped_bar_chart(
    categories: list[str],
    series: dict[str, list[float]],
    title: str,
    *,
    height: int = 360,
    suffix: str = "",
) -> go.Figure | None:
    if not categories or not series:
        return None
    fig = go.Figure()
    for name, values in series.items():
        fig.add_trace(
            go.Bar(
                name=name,
                x=categories,
                y=values,
                text=[f"{value:,.0f}".replace(",", " ") for value in values],
                textposition="outside",
                cliponaxis=False,
                hovertemplate="%{x}<br>" + name + " : %{y:,.2f}" + suffix + "<extra></extra>",
            )
        )
    _layout(fig, title, height=height, show_legend=True)
    fig.update_layout(barmode="group", bargap=0.3, bargroupgap=0.08)
    return fig


def _rgba(hex_color: str, alpha: float) -> str:
    hex_color = hex_color.lstrip("#")
    if len(hex_color) != 6:
        return f"rgba(11,93,79,{alpha})"
    red, green, blue = (int(hex_color[index : index + 2], 16) for index in (0, 2, 4))
    return f"rgba({red},{green},{blue},{alpha})"
