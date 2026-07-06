# RISK_ON / RISK_OFF Rotator — Requirements for Fixing the Strategy & Implementation

*Author perspective: US-rates PM. This document diagnoses why the Zeberg–Salomon
RISK_ON/RISK_OFF rotator produces poor backtest returns and specifies concrete
fixes to the **strategy design** and its **implementation**. Current code:
`src/analysis/zeberg.py::_run_state_machine` (signal) and
`src/analysis/backtest.py::backtest_rotator` (P&L).*

---

## 1. Evidence — the rotator adds no value

Measured on the cached history (378 months, 1995–2026, 7 switches, 44.4% of the
time in RISK_OFF):

| Sleeve | CAGR | Vol | Sharpe | MaxDD |
|---|---:|---:|---:|---:|
| **Rotator strategy** | **3.28%** | 5.76% | **0.59** | −15.8% |
| Buy-and-hold 10Y | 4.39% | 7.65% | 0.60 | −26.0% |
| Cash (T-bills) | 2.50% | 0.62% | 3.96 | 0.0% |
| Always-invested 5Y (belly) | 3.71% | — | — | — |

**Verdict:** the rotator earns **less than buy-and-hold 10Y at the same Sharpe
(0.59 vs 0.60)** and less than a static belly. It is economically equivalent to a
constant ~44% duration / 56% cash blend — the timing overlay contributes ~nothing.
Average monthly return is **+0.433% in RISK_OFF vs +0.163% in RISK_ON** (RISK_ON is
just T-bill carry), so more than half the sample earns cash.

Switch log:

```
1998-02 RISK_OFF   2003-09 RISK_ON   2007-10 RISK_OFF   2010-03 RISK_ON
2019-02 RISK_OFF   2021-03 RISK_ON   2022-09 RISK_OFF (still on)
```

The **2022-09 RISK_OFF** is the signature failure: the rotator went **long duration
into the worst bond bear market in 40 years** (10Y ~3.5% → ~5% through 2023) because
the leading composite inverted while the Fed was mid-hiking-cycle.

---

## 2. Root-cause diagnosis

### D1 — The RISK_ON leg sits in cash (design + backtest misrepresentation)
The framework's own thesis (Guide tab) is *RISK_ON → equities, RISK_OFF → long
duration.* But `backtest_rotator` implements RISK_ON as **T-bills**. Over a secular
bond bull market, being in cash 56% of the time guarantees underperformance vs
buy-and-hold duration, and it **misrepresents** the actual strategy (which should be
long risk assets in RISK_ON). A market-timing signal that de-risks to cash more than
half the time cannot beat the asset it's timing unless the RISK_ON leg is invested in
something with a positive risk premium.

### D2 — No inflation/policy guardrail on the duration trade (the 2022 blow-up)
The framework deliberately **ignores inflation for phase ID** ("inflation is
lagging"). That is fine for *dating the cycle* but catastrophic for *timing the
duration trade*: in 2022 leading indicators rolled over (Iceberg) while CPI was 8%
and the Fed was hiking 75bp/meeting. The rotator went long duration and got run over.
Duration P&L is driven by the **policy path and inflation**, which the signal
explicitly excludes.

### D3 — Late entry (smoothing + confirmation lag)
The composite is monthly-resampled, rolling-z (120m), then **EMA-smoothed
(span=5)**, and RISK_OFF requires **`CONFIRM_PERIODS=3`** consecutive months below
`ICEBERG_THRESHOLD=-0.3`. Flight-to-quality bond rallies happen *fast* at the onset
of a growth scare; a 3-month-confirmed, EMA-lagged signal enters **after** the first
leg of the rally.

### D4 — Slow, asymmetric re-entry (holds duration into the reflation selloff)
Exit back to RISK_ON needs LEI **> `REENTRY_LEVEL=+0.10` for `REENTRY_CONFIRM=3`
months** *and* not sinking, plus **`MIN_HOLD_MONTHS=6`**. So the strategy stays long
duration deep into the recovery — exactly when yields rise (bear-steepener) — giving
back gains. The entry/exit asymmetry is not justified by any duration-return
asymmetry.

### D5 — Binary, unsized exposure
State is a hard RISK_ON/RISK_OFF flip. The Slowdown phase (leading down, coincident
firm) — where the framework says to *begin extending duration* — earns nothing until
a full flip. A 0/1 switch also maximises single-decision risk (7 bets in 31 years).

### D6 — RISK_OFF leg uses the 10Y, not the long end
`_monthly_total_return(d10, duration=8.5)`. The genuine flight-to-quality convexity
lives in the **20–30Y**. Using the 10Y understates the RISK_OFF payoff that is
supposed to justify the trade.

### D7 — Backtest realism gaps
Fixed 8.5y duration across all regimes; **no roll-down**, **no transaction costs**,
**no vintage data** (signals built on latest-revised macro → look-ahead, see econ
#2), and the only benchmarks are 10Y and cash (no invested/duration-neutral or
60/40 comparator). This flatters or distorts the read.

---

## 3. Strategy fixes (design requirements)

### S1 — Always-invested, sized duration rotation (fixes D1, D5, D6) — **P0**
Replace the binary cash/10Y switch with a **continuous duration tilt that is always
invested in Treasuries**:
- Map the signal to a **target portfolio duration** on a scale, e.g.
  `target_dur = base_dur + tilt × span`, where `tilt ∈ [−1, +1]` comes from the
  composite level/slope (reuse the Portfolio tab's `duration_tilt`).
- RISK_OFF ⇒ long end (20–30Y, dur ~17); Neutral ⇒ belly (~5–7Y); RISK_ON-extreme ⇒
  short (2Y/bills). The book is never in 100% cash.
- If the tool is meant to represent the **full** Zeberg–Salomon strategy, add an
  **equity leg for RISK_ON** (S&P total return proxy) as a selectable mode, since
  that is the actual thesis and the honest benchmark.

### S2 — Inflation / policy guardrail on the RISK_OFF duration trade (fixes D2) — **P0**
Gate or scale the RISK_OFF (long-duration) allocation by the **policy/inflation
regime**:
- Do **not** take maximum long duration while the **Fed is actively hiking** and/or
  **core inflation is far above target and not falling**. Concretely: require
  `real policy rate rising` **and** `inflation momentum > 0` to *cap* duration
  (e.g. tilt clamped ≤ 0) even if the Iceberg has fired.
- Use market signals that lead policy: **front-end momentum (2Y yield direction),
  Fed-funds/SOFR-implied path turning, inflation breakeven momentum**. Extend
  duration only once the front end has stopped rising (the market has priced peak
  policy). This single rule would have avoided the 2022-09 loss.

### S3 — Faster, market-confirmed entry (fixes D3) — **P1**
- Reduce smoothing/confirmation for the *entry* trigger: `EMA_SPAN 5→3`,
  `CONFIRM_PERIODS 3→2`.
- Add a **fast market overlay** that can trigger RISK_OFF ahead of the macro
  composite: e.g. HY OAS momentum (BAMLH0A0HYM2), MOVE spike, curve bull-flattening,
  equity drawdown. Enter when *either* the macro Iceberg *or* the market-stress
  overlay fires (with the S2 guardrail still applied).

### S4 — Symmetric / earlier exit (fixes D4) — **P1**
- Re-enter RISK_ON (cut duration) as soon as the **leading composite slope turns
  positive through −band**, rather than waiting for +0.10 held for 3 months.
- Add a **duration take-profit / trailing stop**: when the long-duration trade has
  rallied and the curve begins to bull-steepen (front end falling faster), scale out.
- Keep `MIN_HOLD` only as an anti-whipsaw floor (e.g. 3 months), not 6.

### S5 — Continuous exposure & risk sizing (fixes D5) — **P1**
- Size the tilt by **conviction** (recession probability from the calibrated model,
  composite depth) rather than 0/1.
- Optionally **vol-target** the sleeve (scale notional to a fixed ex-ante vol) so the
  RISK_OFF and RISK_ON legs contribute comparable risk.

---

## 4. Implementation requirements

### I1 — `zeberg.py::_run_state_machine` → emit a continuous target, not just events — **P0**
- Add a function that returns a **monthly target-duration (or tilt) series** over the
  full composite history, not only discrete `switch_events`.
- Inputs: leading level + slope, coincident level, and the **new guardrail inputs**
  (front-end 2Y momentum, inflation momentum, policy-path direction).
- Keep `switch_events` for the UI table, but derive them from sign changes of the
  continuous tilt so the table and the backtest use **one source of truth**.
- Parameterise thresholds (`ICEBERG_THRESHOLD`, `CONFIRM_PERIODS`, `EMA_SPAN`,
  `REENTRY_*`, `MIN_HOLD_MONTHS`) as function arguments so they can be swept.

### I2 — `backtest.py` — invested, multi-tenor, sized total return — **P0**
- Replace the RISK_ON=cash leg. `backtest_rotator` must accept a **target-duration
  (or per-tenor weight) series** and build the strategy return from an **always-
  invested** Treasury total return at the targeted duration.
- Build total returns from **multiple tenors** (2Y/5Y/10Y/20Y/30Y) with
  tenor-appropriate durations, and interpolate the book to the target duration.
- Add **roll-down** to the monthly total-return model (carry + roll − dur×Δy +
  ½·conv·Δy²), reusing the logic in `bond_portfolio._return_components`.
- Add a **transaction-cost** parameter (bp per unit turnover) and subtract it on
  rebalances; report **turnover**.
- Add an optional **equity RISK_ON leg** (S&P TR proxy from yfinance) selectable via
  a mode flag, to backtest the true Zeberg–Salomon strategy.

### I3 — Guardrail wiring — **P0**
- Feed 2Y (`DGS2`), Fed-funds/SOFR path (`DFEDTARU`, `SOFR`), core inflation
  momentum (`PCEPILFE`/`CPILFESL`) and breakeven momentum (`T10YIE`) into the signal
  per S2. These series are already loaded (`load_yields`, `load_external_data`,
  KPI set) — no new data source required.

### I4 — Point-in-time signal for the backtest — **P1**
- Build the composites for the backtest from **vintage (ALFRED) data** (econ #2
  infra now exists via `realtime_start/end`) so historical switches reflect
  information available at the time. Latest-revised data may remain for the live read.

### I5 — Reporting & benchmarks — **P1**
- Add benchmarks: **buy-and-hold 10Y, always-belly (constant ~5–7y duration),
  duration-neutral, and 60/40** (if equity leg enabled).
- Report **per-trade attribution** (entry/exit date, holding period, P&L, yield
  move, whether validated), **hit-rate**, **turnover**, and **rolling excess return
  vs benchmark**, in addition to CAGR/Vol/Sharpe/MaxDD.
- Surface a **parameter-sensitivity** view (Sharpe across threshold/confirmation
  grids) so the config is not silently overfit.

### I6 — UI (`app.py::tab_zeberg`) — **P2**
- Show the continuous target-duration line alongside the composites.
- Replace the equity-vs-cash chart with the invested-strategy vs benchmark set.
- Display the guardrail state ("duration capped: Fed hiking / inflation hot") so the
  user sees *why* the rotator is (or isn't) long duration.

---

## 5. Acceptance / validation criteria

The revised rotator is accepted only if, on the same 1995–2026 sample **and** an
out-of-sample split (e.g. pre-2010 fit / post-2010 test):

1. **Beats buy-and-hold 10Y on Sharpe** by a meaningful margin (target Sharpe
   ≥ 0.85 vs the current 0.60), not merely by de-risking.
2. **Smaller max drawdown** than buy-and-hold 10Y (< −26%), and specifically **no
   long-duration position established during the 2022 hiking cycle** (the S2
   guardrail must show `tilt ≤ 0` from H1-2022 until the front end peaks).
3. **Positive excess return vs the always-belly benchmark** after transaction costs.
4. **Turnover is plausible** (no month-to-month whipsawing) and results are **robust**
   across the parameter grid (no single fragile threshold).
5. The **live UI switch table, the continuous tilt, and the backtest** all derive
   from the **same signal function** (no divergence between what is shown and what is
   tested).

---

## 6. Priority summary

| Priority | Items | Rationale |
|---|---|---|
| **P0 (must fix)** | S1, S2, I1, I2, I3 | Eliminates the two structural failures — cash RISK_ON leg and the un-guardrailed 2022 duration blow-up — that make the strategy worse than buy-and-hold. |
| **P1** | S3, S4, S5, I4, I5 | Timing, sizing, honesty of the backtest. |
| **P2** | I6 | Transparency in the UI. |

*Bottom line: the rotator underperforms because it (a) parks 56% of the time in cash
and (b) buys duration into hiking cycles. Fix those two — always-invested sized
duration + an inflation/policy guardrail — before touching anything else.*
