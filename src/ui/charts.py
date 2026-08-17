"""Plotly chart builders for the dashboard."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from src.config.indicators import YieldPoint
from src.analysis.quant import KpiResult
from src.analysis.business_cycle import CycleState, PHASES

_TEMPLATE = "plotly_dark"
_BG = "#0d1117"
_SURFACE = "#161b22"
_GRID = "#21262d"
_ACCENT = "#58a6ff"
_POS = "#3fb950"
_NEG = "#f85149"
_NEUTRAL = "#e3b341"
_MUTED = "#8b949e"
_TEXT = "#c9d1d9"


def _style(fig: go.Figure, height: int, *, title: str = "",
           legend_below: bool = False, margins: dict | None = None) -> go.Figure:
    """Apply consistent dark-terminal styling to any figure."""
    m = margins or dict(l=4, r=4, t=32 if title else 8, b=8)
    fig.update_layout(
        template=_TEMPLATE,
        paper_bgcolor=_BG,
        plot_bgcolor=_SURFACE,
        height=height,
        title=dict(text=title, font=dict(size=13, color=_TEXT)) if title else dict(text=""),
        margin=m,
        font=dict(color=_TEXT, size=11),
    )
    if legend_below:
        fig.update_layout(legend=dict(orientation="h", y=-0.12, font=dict(size=10)))
    fig.update_xaxes(gridcolor=_GRID, zerolinecolor=_GRID)
    fig.update_yaxes(gridcolor=_GRID, zerolinecolor=_GRID)
    return fig


def line_chart(series: pd.Series, title: str, units: str = "",
               color: str = _ACCENT) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=series.index, y=series.values, mode="lines",
        line=dict(color=color, width=2), name=title,
        hovertemplate="%{x|%b %Y}: %{y:.2f}<extra></extra>",
    ))
    _style(fig, 200, title=title)
    fig.update_layout(yaxis_title=units, showlegend=False)
    return fig


def kpi_line_with_bands(res: KpiResult) -> go.Figure:
    """Transformed series with mean +/- 1σ bands and a zero line."""
    s = res.transformed
    mu = s.mean()
    sigma = s.std(ddof=0)
    fig = go.Figure()
    fig.add_hrect(y0=mu - sigma, y1=mu + sigma,
                  fillcolor="rgba(88,166,255,0.08)", line_width=0)
    fig.add_hline(y=mu, line=dict(color=_MUTED, width=1, dash="dot"))
    fig.add_trace(go.Scatter(
        x=s.index, y=s.values, mode="lines",
        line=dict(color=_ACCENT, width=2),
        hovertemplate="%{x|%b %Y}: %{y:.2f}<extra></extra>",
    ))
    _style(fig, 260, title=f"{res.indicator.name} ({res.indicator.units})")
    fig.update_layout(showlegend=False)
    return fig


def yield_curve_chart(points: list[YieldPoint], latest: dict[str, float],
                      prior: dict[str, float] | None = None,
                      prior_label: str = "1M ago") -> go.Figure:
    """Current vs prior treasury curve across maturities."""
    xs, ys, labels = [], [], []
    for p in points:
        v = latest.get(p.series_id)
        if v is None or (isinstance(v, float) and math.isnan(v)):
            continue
        xs.append(p.maturity_years)
        ys.append(v)
        labels.append(p.label)

    fig = go.Figure()
    if prior:
        pxs, pys = [], []
        for p in points:
            v = prior.get(p.series_id)
            if v is None or (isinstance(v, float) and math.isnan(v)):
                continue
            pxs.append(p.maturity_years)
            pys.append(v)
        fig.add_trace(go.Scatter(
            x=pxs, y=pys, mode="lines+markers", name=prior_label,
            line=dict(color=_MUTED, width=1.5, dash="dash"),
            marker=dict(size=5),
        ))
    fig.add_trace(go.Scatter(
        x=xs, y=ys, mode="lines+markers+text", name="Current",
        text=labels, textposition="top center",
        line=dict(color=_ACCENT, width=2.5), marker=dict(size=7),
    ))
    _style(fig, 340, legend_below=True, margins=dict(l=4, r=4, t=8, b=40))
    fig.update_layout(
        xaxis=dict(title="Maturity (years)", type="log", gridcolor=_GRID),
        yaxis=dict(title="Yield (%)", gridcolor=_GRID),
    )
    return fig


def yield_history_chart(history: dict[str, pd.Series], labels: dict[str, str]) -> go.Figure:
    palette = [_ACCENT, _POS, _NEUTRAL, _NEG, "#a371f7", "#f0883e"]
    fig = go.Figure()
    for i, (sid, series) in enumerate(history.items()):
        if series is None or series.empty:
            continue
        fig.add_trace(go.Scatter(
            x=series.index, y=series.values, mode="lines",
            name=labels.get(sid, sid),
            line=dict(width=1.6, color=palette[i % len(palette)]),
        ))
    _style(fig, 320, legend_below=True, margins=dict(l=4, r=4, t=8, b=40))
    fig.update_layout(yaxis_title="Yield (%)")
    return fig


def spread_chart(series: pd.Series, label: str) -> go.Figure:
    fig = go.Figure()
    colors = np.where(series.values >= 0, _POS, _NEG)
    fig.add_trace(go.Bar(
        x=series.index, y=series.values, marker_color=colors,
        hovertemplate="%{x|%b %Y}: %{y:.2f}pp<extra></extra>",
    ))
    fig.add_hline(y=0, line=dict(color=_MUTED, width=1))
    _style(fig, 200, title=label)
    fig.update_layout(yaxis_title="Spread (pp)", showlegend=False)
    return fig


def curve_surface(history_df: pd.DataFrame, maturities: list[float]) -> go.Figure:
    """3D surface of the yield curve over time.

    ``history_df`` columns are maturities (years), index is dates.
    """
    z = history_df.values
    fig = go.Figure(data=[go.Surface(
        z=z, x=maturities, y=history_df.index,
        colorscale="Blues", showscale=True,
        colorbar=dict(title="Yield %", tickfont=dict(size=10)),
    )])
    _style(fig, 480, margins=dict(l=0, r=0, t=8, b=0))
    fig.update_layout(scene=dict(
        xaxis=dict(title="Maturity (yrs)", backgroundcolor=_BG, gridcolor=_GRID),
        yaxis=dict(title="Date", backgroundcolor=_BG, gridcolor=_GRID),
        zaxis=dict(title="Yield (%)", backgroundcolor=_BG, gridcolor=_GRID),
        bgcolor=_BG,
    ))
    return fig


def cycle_clock(state: CycleState) -> go.Figure:
    """Investment-clock style quadrant plot with the current position."""
    fig = go.Figure()

    quads = [
        (0, 0, 3, 3, PHASES["Expansion / Overheat"]["color"], "Overheat"),
        (-3, 0, 0, 3, PHASES["Slowdown / Stagflation"]["color"], "Stagflation"),
        (-3, -3, 0, 0, PHASES["Contraction / Reflation"]["color"], "Reflation"),
        (0, -3, 3, 0, PHASES["Recovery"]["color"], "Recovery"),
    ]
    for x0, y0, x1, y1, color, name in quads:
        fig.add_shape(type="rect", x0=x0, y0=y0, x1=x1, y1=y1,
                      fillcolor=color, opacity=0.12, line_width=0, layer="below")
        fig.add_annotation(x=(x0 + x1) / 2, y=(y0 + y1) / 2, text=name,
                           showarrow=False, font=dict(color=color, size=12))

    fig.add_hline(y=0, line=dict(color=_MUTED, width=1))
    fig.add_vline(x=0, line=dict(color=_MUTED, width=1))

    gx = max(-3, min(3, state.growth_score))
    gy = max(-3, min(3, state.inflation_score))
    fig.add_trace(go.Scatter(
        x=[0, gx], y=[0, gy], mode="lines",
        line=dict(color=_TEXT, width=1.5), hoverinfo="skip", showlegend=False,
    ))
    fig.add_trace(go.Scatter(
        x=[gx], y=[gy], mode="markers+text",
        marker=dict(size=16, color=state.color, line=dict(color="#fff", width=2)),
        text=["● now"], textposition="top center", textfont=dict(color="#fff"),
        hovertemplate=f"Growth {state.growth_score:+.2f}σ<br>Inflation {state.inflation_score:+.2f}σ<extra></extra>",
        showlegend=False,
    ))
    _style(fig, 380)
    fig.update_layout(
        xaxis=dict(title="← weaker   Growth   stronger →", range=[-3, 3], zeroline=False),
        yaxis=dict(title="← disinflation   Inflation   reflation →", range=[-3, 3], zeroline=False),
    )
    return fig


def gauge(value: float, title: str, vmin: float = 0, vmax: float = 100,
          suffix: str = "%", threshold: float | None = None) -> go.Figure:
    steps = [
        {"range": [vmin, vmax * 0.33], "color": "rgba(63,185,80,0.28)"},
        {"range": [vmax * 0.33, vmax * 0.66], "color": "rgba(227,179,65,0.28)"},
        {"range": [vmax * 0.66, vmax], "color": "rgba(248,81,73,0.28)"},
    ]
    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=value,
        number={"suffix": suffix, "font": {"size": 30, "color": _TEXT}},
        title={"text": title, "font": {"size": 12, "color": _MUTED}},
        gauge={
            "axis": {"range": [vmin, vmax], "tickfont": {"size": 10}},
            "bar": {"color": _ACCENT},
            "bgcolor": _SURFACE,
            "bordercolor": _GRID,
            "steps": steps,
            "threshold": ({"line": {"color": _NEG, "width": 3}, "value": threshold}
                          if threshold is not None else None),
        },
    ))
    fig.update_layout(template=_TEMPLATE, paper_bgcolor=_BG, height=220,
                      margin=dict(l=20, r=20, t=40, b=10))
    return fig


def zeberg_composite_chart(leading: pd.Series, coincident: pd.Series,
                           lagging: pd.Series, events: list[dict],
                           iceberg_threshold: float = -0.3,
                           sinking_threshold: float = -0.5) -> go.Figure:
    """Leading / Coincident / Lagging composites vs the equilibrium line."""
    fig = go.Figure()

    fig.add_hrect(y0=sinking_threshold, y1=iceberg_threshold,
                  fillcolor="rgba(227,179,65,0.08)", line_width=0, layer="below")
    fig.add_hrect(y0=-10, y1=sinking_threshold,
                  fillcolor="rgba(248,81,73,0.08)", line_width=0, layer="below")
    fig.add_hline(y=0, line=dict(color=_MUTED, width=1.5),
                  annotation_text="Equilibrium", annotation_position="top left",
                  annotation_font=dict(color=_MUTED, size=10))
    fig.add_hline(y=iceberg_threshold, line=dict(color=_NEUTRAL, width=1, dash="dot"),
                  annotation_text="Iceberg", annotation_position="bottom left",
                  annotation_font=dict(color=_NEUTRAL, size=10))
    fig.add_hline(y=sinking_threshold, line=dict(color=_NEG, width=1, dash="dot"),
                  annotation_text="Sinking", annotation_position="bottom left",
                  annotation_font=dict(color=_NEG, size=10))

    fig.add_trace(go.Scatter(x=leading.index, y=leading.values, mode="lines",
                             name="Leading", line=dict(color=_ACCENT, width=2.5)))
    fig.add_trace(go.Scatter(x=coincident.index, y=coincident.values, mode="lines",
                             name="Coincident", line=dict(color=_POS, width=2.5)))
    if lagging is not None and not lagging.empty:
        fig.add_trace(go.Scatter(x=lagging.index, y=lagging.values, mode="lines",
                                 name="Lagging", line=dict(color=_NEUTRAL, width=1.5, dash="dash")))

    for ev in events[-12:]:
        color = _NEG if ev["to_state"] == "RISK_OFF" else _POS
        fig.add_vline(x=ev["date"], line=dict(color=color, width=1, dash="dot"))

    _style(fig, 380, legend_below=True, margins=dict(l=4, r=4, t=8, b=40))
    fig.update_layout(yaxis_title="σ from equilibrium")
    return fig


def zeberg_phase_bar(state) -> go.Figure:
    """Horizontal position bar showing leading vs coincident vs lagging levels."""
    labels = ["Leading", "Coincident", "Lagging"]
    vals = [state.leading, state.coincident, state.lagging]
    colors = [_ACCENT, _POS, _NEUTRAL]
    fig = go.Figure()
    fig.add_trace(go.Bar(
        y=labels, x=vals, orientation="h",
        marker_color=colors,
        text=[f"{v:+.2f}σ" for v in vals], textposition="auto",
    ))
    fig.add_vline(x=0, line=dict(color=_MUTED, width=1.5))
    fig.add_vline(x=-0.3, line=dict(color=_NEUTRAL, width=1, dash="dot"))
    fig.add_vline(x=-0.5, line=dict(color=_NEG, width=1, dash="dot"))
    _style(fig, 200)
    fig.update_layout(xaxis_title="σ from equilibrium", showlegend=False)
    return fig


def allocation_donut(labels: list[str], weights: list[float],
                     title: str = "") -> go.Figure:
    colors = [_ACCENT, _POS, _NEUTRAL]
    fig = go.Figure(go.Pie(
        labels=labels, values=weights, hole=0.60,
        marker=dict(colors=colors[:len(labels)],
                    line=dict(color=_BG, width=2)),
        textinfo="label+percent", textposition="outside",
        sort=False,
    ))
    _style(fig, 280, title=title,
           margins=dict(l=10, r=10, t=32 if title else 8, b=10))
    fig.update_layout(showlegend=False)
    return fig


def duration_tilt_gauge(tilt: float) -> go.Figure:
    """Gauge for the duration tilt in [-1, 1] (short ↔ long)."""
    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=tilt,
        number={"valueformat": "+.2f", "font": {"size": 30, "color": _TEXT}},
        title={"text": "Duration tilt  (−1 short ↔ +1 long)", "font": {"size": 11, "color": _MUTED}},
        gauge={
            "axis": {"range": [-1, 1], "tickfont": {"size": 10}},
            "bar": {"color": _ACCENT},
            "bgcolor": _SURFACE,
            "bordercolor": _GRID,
            "steps": [
                {"range": [-1, -0.25], "color": "rgba(63,185,80,0.25)"},
                {"range": [-0.25, 0.25], "color": "rgba(139,148,158,0.15)"},
                {"range": [0.25, 1], "color": "rgba(88,166,255,0.28)"},
            ],
            "threshold": {"line": {"color": "#fff", "width": 3}, "value": tilt},
        },
    ))
    fig.update_layout(template=_TEMPLATE, paper_bgcolor=_BG, height=220,
                      margin=dict(l=20, r=20, t=40, b=10))
    return fig
