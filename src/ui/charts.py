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
_ACCENT = "#4C8BF5"

def line_chart(series: pd.Series, title: str, units: str = "",
               color: str = _ACCENT) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=series.index, y=series.values, mode="lines",
        line=dict(color=color, width=2), name=title,
        hovertemplate="%{x|%b %Y}: %{y:.2f}<extra></extra>",
    ))
    fig.update_layout(
        template=_TEMPLATE, title=title, height=300,
        margin=dict(l=10, r=10, t=40, b=10),
        yaxis_title=units, showlegend=False,
    )
    return fig


def kpi_line_with_bands(res: KpiResult) -> go.Figure:
    """Transformed series with mean +/- 1σ bands and a zero line."""
    s = res.transformed
    mu = s.mean()
    sigma = s.std(ddof=0)
    fig = go.Figure()
    fig.add_hrect(y0=mu - sigma, y1=mu + sigma, fillcolor="rgba(120,120,160,0.12)",
                  line_width=0)
    fig.add_hline(y=mu, line=dict(color="#888", width=1, dash="dot"))
    fig.add_trace(go.Scatter(
        x=s.index, y=s.values, mode="lines",
        line=dict(color=_ACCENT, width=2),
        hovertemplate="%{x|%b %Y}: %{y:.2f}<extra></extra>",
    ))
    fig.update_layout(
        template=_TEMPLATE,
        title=f"{res.indicator.name} ({res.indicator.units})",
        height=320, margin=dict(l=10, r=10, t=40, b=10), showlegend=False,
    )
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
            line=dict(color="#888", width=1.5, dash="dash"),
        ))
    fig.add_trace(go.Scatter(
        x=xs, y=ys, mode="lines+markers+text", name="Current",
        text=labels, textposition="top center",
        line=dict(color=_ACCENT, width=3), marker=dict(size=8),
    ))
    fig.update_layout(
        template=_TEMPLATE, title="U.S. Treasury Yield Curve",
        height=420, margin=dict(l=10, r=10, t=50, b=10),
        xaxis_title="Maturity (years, log)", yaxis_title="Yield (%)",
        xaxis_type="log",
    )
    return fig


def yield_history_chart(history: dict[str, pd.Series], labels: dict[str, str]) -> go.Figure:
    fig = go.Figure()
    for sid, series in history.items():
        if series is None or series.empty:
            continue
        fig.add_trace(go.Scatter(
            x=series.index, y=series.values, mode="lines",
            name=labels.get(sid, sid), line=dict(width=1.6),
        ))
    fig.update_layout(
        template=_TEMPLATE, title="Treasury Yields — History",
        height=420, margin=dict(l=10, r=10, t=50, b=10),
        yaxis_title="Yield (%)", legend=dict(orientation="h", y=-0.2),
    )
    return fig


def spread_chart(series: pd.Series, label: str) -> go.Figure:
    fig = go.Figure()
    colors = np.where(series.values >= 0, "#2ecc71", "#e74c3c")
    fig.add_trace(go.Bar(
        x=series.index, y=series.values, marker_color=colors,
        hovertemplate="%{x|%b %Y}: %{y:.2f}pp<extra></extra>",
    ))
    fig.add_hline(y=0, line=dict(color="#ccc", width=1))
    fig.update_layout(
        template=_TEMPLATE, title=f"Yield Curve Spread: {label}",
        height=320, margin=dict(l=10, r=10, t=50, b=10),
        yaxis_title="Spread (pp)", showlegend=False,
    )
    return fig


def curve_surface(history_df: pd.DataFrame, maturities: list[float]) -> go.Figure:
    """3D surface of the yield curve over time.

    ``history_df`` columns are maturities (years), index is dates.
    """
    z = history_df.values
    fig = go.Figure(data=[go.Surface(
        z=z, x=maturities, y=history_df.index,
        colorscale="Viridis", showscale=True,
        colorbar=dict(title="Yield %"),
    )])
    fig.update_layout(
        template=_TEMPLATE, title="Yield Curve Surface (Time × Maturity)",
        height=560, margin=dict(l=0, r=0, t=50, b=0),
        scene=dict(
            xaxis_title="Maturity (yrs)",
            yaxis_title="Date",
            zaxis_title="Yield (%)",
        ),
    )
    return fig


def cycle_clock(state: CycleState) -> go.Figure:
    """Investment-clock style quadrant plot with the current position."""
    fig = go.Figure()

    # Quadrant backgrounds
    quads = [
        (0, 0, 3, 3, PHASES["Expansion / Overheat"]["color"], "Overheat"),
        (-3, 0, 0, 3, PHASES["Slowdown / Stagflation"]["color"], "Stagflation"),
        (-3, -3, 0, 0, PHASES["Contraction / Reflation"]["color"], "Reflation"),
        (0, -3, 3, 0, PHASES["Recovery"]["color"], "Recovery"),
    ]
    for x0, y0, x1, y1, color, name in quads:
        fig.add_shape(type="rect", x0=x0, y0=y0, x1=x1, y1=y1,
                      fillcolor=color, opacity=0.14, line_width=0, layer="below")
        fig.add_annotation(x=(x0 + x1) / 2, y=(y0 + y1) / 2, text=name,
                           showarrow=False, font=dict(color=color, size=13))

    fig.add_hline(y=0, line=dict(color="#666", width=1))
    fig.add_vline(x=0, line=dict(color="#666", width=1))

    gx = max(-3, min(3, state.growth_score))
    gy = max(-3, min(3, state.inflation_score))
    fig.add_trace(go.Scatter(
        x=[0, gx], y=[0, gy], mode="lines", line=dict(color="#fff", width=2),
        hoverinfo="skip", showlegend=False,
    ))
    fig.add_trace(go.Scatter(
        x=[gx], y=[gy], mode="markers+text",
        marker=dict(size=18, color=state.color, line=dict(color="#fff", width=2)),
        text=["● now"], textposition="top center", textfont=dict(color="#fff"),
        hovertemplate=f"Growth {state.growth_score:+.2f}σ<br>Inflation {state.inflation_score:+.2f}σ<extra></extra>",
        showlegend=False,
    ))
    fig.update_layout(
        template=_TEMPLATE, title="Business-Cycle Clock",
        height=440, margin=dict(l=10, r=10, t=50, b=10),
        xaxis=dict(title="← weaker   Growth momentum   stronger →", range=[-3, 3], zeroline=False),
        yaxis=dict(title="← disinflation   Inflation   reflation →", range=[-3, 3], zeroline=False),
    )
    return fig


def gauge(value: float, title: str, vmin: float = 0, vmax: float = 100,
          suffix: str = "%", threshold: float | None = None) -> go.Figure:
    steps = [
        {"range": [vmin, vmax * 0.33], "color": "rgba(46,204,113,0.35)"},
        {"range": [vmax * 0.33, vmax * 0.66], "color": "rgba(241,196,15,0.35)"},
        {"range": [vmax * 0.66, vmax], "color": "rgba(231,76,60,0.35)"},
    ]
    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=value,
        number={"suffix": suffix},
        title={"text": title, "font": {"size": 15}},
        gauge={
            "axis": {"range": [vmin, vmax]},
            "bar": {"color": _ACCENT},
            "steps": steps,
            "threshold": ({"line": {"color": "red", "width": 3}, "value": threshold}
                          if threshold is not None else None),
        },
    ))
    fig.update_layout(template=_TEMPLATE, height=260,
                      margin=dict(l=20, r=20, t=50, b=10))
    return fig


def zeberg_composite_chart(leading: pd.Series, coincident: pd.Series,
                           lagging: pd.Series, events: list[dict],
                           iceberg_threshold: float = -0.3,
                           sinking_threshold: float = -0.5) -> go.Figure:
    """Leading / Coincident / Lagging composites vs the equilibrium line."""
    fig = go.Figure()

    # Equilibrium line and threshold bands.
    fig.add_hrect(y0=sinking_threshold, y1=iceberg_threshold,
                  fillcolor="rgba(241,196,15,0.10)", line_width=0, layer="below")
    fig.add_hrect(y0=-10, y1=sinking_threshold,
                  fillcolor="rgba(231,76,60,0.10)", line_width=0, layer="below")
    fig.add_hline(y=0, line=dict(color="#aaa", width=1.5),
                  annotation_text="Equilibrium", annotation_position="top left")
    fig.add_hline(y=iceberg_threshold, line=dict(color="#f1c40f", width=1, dash="dot"),
                  annotation_text="Iceberg", annotation_position="bottom left")
    fig.add_hline(y=sinking_threshold, line=dict(color="#e74c3c", width=1, dash="dot"),
                  annotation_text="Sinking", annotation_position="bottom left")

    fig.add_trace(go.Scatter(x=leading.index, y=leading.values, mode="lines",
                             name="Leading (LEI)", line=dict(color="#4C8BF5", width=2.5)))
    fig.add_trace(go.Scatter(x=coincident.index, y=coincident.values, mode="lines",
                             name="Coincident (COI)", line=dict(color="#2ecc71", width=2.5)))
    if lagging is not None and not lagging.empty:
        fig.add_trace(go.Scatter(x=lagging.index, y=lagging.values, mode="lines",
                                 name="Lagging (LAG)", line=dict(color="#e67e22", width=1.5, dash="dash")))

    for ev in events[-12:]:
        color = "#e74c3c" if ev["to_state"] == "RISK_OFF" else "#2ecc71"
        fig.add_vline(x=ev["date"], line=dict(color=color, width=1, dash="dot"))

    fig.update_layout(
        template=_TEMPLATE, title="Zeberg Business-Cycle Model — Composite Indices",
        height=460, margin=dict(l=10, r=10, t=50, b=10),
        yaxis_title="Standardized deviation from equilibrium (σ)",
        legend=dict(orientation="h", y=-0.15),
    )
    return fig


def zeberg_phase_bar(state) -> go.Figure:
    """Horizontal position bar showing leading vs coincident vs lagging levels."""
    labels = ["Leading", "Coincident", "Lagging"]
    vals = [state.leading, state.coincident, state.lagging]
    colors = ["#4C8BF5", "#2ecc71", "#e67e22"]
    fig = go.Figure()
    fig.add_trace(go.Bar(
        y=labels, x=vals, orientation="h",
        marker_color=colors,
        text=[f"{v:+.2f}σ" for v in vals], textposition="auto",
    ))
    fig.add_vline(x=0, line=dict(color="#aaa", width=1.5))
    fig.add_vline(x=-0.3, line=dict(color="#f1c40f", width=1, dash="dot"))
    fig.add_vline(x=-0.5, line=dict(color="#e74c3c", width=1, dash="dot"))
    fig.update_layout(
        template=_TEMPLATE, title="Composite levels vs equilibrium",
        height=240, margin=dict(l=10, r=10, t=50, b=10),
        xaxis_title="σ from equilibrium", showlegend=False,
    )
    return fig


def allocation_donut(labels: list[str], weights: list[float],
                     title: str = "Recommended allocation") -> go.Figure:
    colors = ["#4C8BF5", "#2ecc71", "#e67e22"]
    fig = go.Figure(go.Pie(
        labels=labels, values=weights, hole=0.55,
        marker=dict(colors=colors[:len(labels)]),
        textinfo="label+percent", textposition="outside",
        sort=False,
    ))
    fig.update_layout(
        template=_TEMPLATE, title=title, height=360,
        margin=dict(l=10, r=10, t=50, b=10),
        showlegend=False,
    )
    return fig


def duration_tilt_gauge(tilt: float) -> go.Figure:
    """Gauge for the duration tilt in [-1, 1] (short ↔ long)."""
    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=tilt,
        number={"valueformat": "+.2f"},
        title={"text": "Duration tilt  (−1 short ↔ +1 long)", "font": {"size": 14}},
        gauge={
            "axis": {"range": [-1, 1]},
            "bar": {"color": _ACCENT},
            "steps": [
                {"range": [-1, -0.25], "color": "rgba(46,204,113,0.35)"},
                {"range": [-0.25, 0.25], "color": "rgba(150,150,160,0.25)"},
                {"range": [0.25, 1], "color": "rgba(52,152,219,0.40)"},
            ],
            "threshold": {"line": {"color": "#fff", "width": 3}, "value": tilt},
        },
    ))
    fig.update_layout(template=_TEMPLATE, height=260,
                      margin=dict(l=20, r=20, t=50, b=10))
    return fig
