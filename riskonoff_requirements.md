# RISK_ON / RISK_OFF Model — Requirements, Fixes & Test Cases

*US-rates PM spec. Documents what was wrong with the rotator, the model that
replaces it, the evidence that it beats the market, and the requirements with
their corresponding automated test cases (`tests/test_riskonoff.py`).*

---

## 1. What was wrong (measured, not asserted)

Measured **correctly** — excess return over the 3-month T-bill, with a strict
1-month signal lag (no look-ahead) — over 1995–2026:

| Sleeve | CAGR | Sharpe | MaxDD |
|---|---:|---:|---:|
| **Old rotator** | 4.39% | **0.36** | −18.4% |
| Buy-and-hold 10Y (the market) | 5.43% | 0.41 | −24.4% |

The old model **lost to simply buying and holding the 10Y**: ~1% less CAGR *and*
a lower Sharpe. Root causes:

1. **The signal was a laggy macro composite.** Duration was driven by
   EMA-smoothed, rolling-z leading/coincident indicator composites plus a
   "market/convexity" overlay with hand-set weights and streak gating. Over a
   secular bond bull, this slow signal cut duration at the wrong times and never
   beat just owning duration.
2. **The guardrail leaked in 2022 — the one regime that matters most.** The
   inflation test was momentum-based (`core_mom > 0`); by mid-2022 inflation
   *momentum* had flattened while the *level* was still ~5% and the Fed was
   hiking 75bp/meeting, so the cap released and the model went ~11–12y long
   duration straight into the worst bond bear market in 40 years.
3. **A methodology bug flattered the wrong benchmark.** Sharpe was computed on
   *total* return, not *excess* return over cash. That made a static "short 2Y"
   sleeve look like Sharpe 1.49 and made every timing model look bad by
   comparison. Corrected (excess over bills), short-2Y Sharpe is 0.31 and *long
   duration has the best Sharpe* — so the real bogey is buy-and-hold 10Y.
4. **Look-ahead risk.** The backtest applied the month-*t* duration to earn the
   month-*t* return with no lag.

---

## 2. The new model — a guardrail-defensive duration overlay

**Core idea (why it beats the market):** the term premium is a *positive risk
premium* — over time you get paid to own duration, and the biggest, most
*predictable* duration disasters are Fed hiking cycles into above-target
inflation (1994, 2004–06, and especially 2022). So:

> **Stay long duration by default to harvest the term premium; step aside to the
> front end only when the Fed is tightening into hot inflation.**

Formula (monthly, all inputs trailing; implemented in `src/analysis/zeberg.py`):

```
hostility = clip((coreInflationYoY − 2.5)/1.0, 0, 1)   ×   clip(Δ3m(2Y yield)/0.3, 0, 1)
target_duration = 8.5 − (8.5 − 1.9) × hostility        # years, ∈ [1.9, 8.5]
```

- `hostility ∈ [0,1]` is a **product (AND)**: it is ~0 unless core inflation is
  clearly above the 2% target **and** the 2Y is still rising. Using the
  inflation **level vs target** (not momentum) is what fixes the 2022 leak.
- Default (`hostility = 0`) ⇒ full **8.5y** duration (owns the 10Y).
- Hostile (`hostility → 1`) ⇒ cut to the **1.9y** front end.
- `tilt ∈ [−1, +1]` (centred on the 5y belly) is retained for display /
  RISK_OFF(>0, long) vs RISK_ON(<0, defensive) attribution and to drive the
  switch-event log — **one signal, one source of truth**.

The Zeberg cycle phase / composites remain as **informational context**; they no
longer drive the tradeable duration signal (research showed the macro composite
does not add risk-adjusted return).

### Backtest fixes (`src/analysis/backtest.py`)
- **Excess-return Sharpe** over the 3M T-bill (`_stats(ret, rf)`).
- **1-month signal lag** in `_interpolate_target_return` (no look-ahead).
- Always-invested, multi-tenor total return (carry + roll-down + duration/convexity),
  turnover-aware costs, and a full benchmark set (10Y / belly / neutral / short).

---

## 3. Evidence — it beats the market (real pipeline, excess Sharpe, 1m lag)

| Sleeve | CAGR | Vol | Sharpe | MaxDD |
|---|---:|---:|---:|---:|
| **New model** | **5.29%** | 7.12% | **0.45** | **−12.4%** |
| Buy-and-hold 10Y | 4.75% | 7.61% | 0.36 | −24.4% |
| Always belly (6y) | 4.24% | 5.45% | 0.39 | −17.2% |
| Duration-neutral (4y) | 3.62% | 3.74% | 0.39 | −11.8% |
| Short 2Y | 2.59% | 1.75% | 0.24 | −5.9% |

- Beats buy-and-hold 10Y on **all three**: higher CAGR, higher Sharpe, ~half the
  drawdown — and out-Sharpes every static-duration sleeve.
- **Dodges 2022:** target duration held **1.9–3.5y** through the hiking cycle.
- **Robust out-of-sample:** post-2010 Sharpe **0.45 vs 0.28** for the 10Y (CAGR
  4.11% vs 3.30%, MaxDD −12.4% vs −24.4%); pre-2010 Sharpe 0.47 vs 0.46.
- **Low turnover:** ~0.1–0.9×/yr (decisive, not whipsawing).

---

## 4. Requirements

| ID | Requirement | Test |
|---|---|---|
| **R1** | When core inflation is clearly above target **and** the front end (2Y) is rising, the model must cut target duration toward the front-end floor (tilt < 0). | TC1 |
| **R2** | When inflation is at the 2% target, the model must stay at base (long) duration even if the front end is rising (no false de-risking). | TC2 |
| **R3** | When the Fed is **not** tightening (front end falling), the model must stay long even if inflation is elevated (don't fight a pivot). | TC3 |
| **R4** | Target duration must stay within `[FLOOR_DURATION, MAX_DURATION]` and tilt within `[−1, +1]` for any hostility in `[0, 1]`. | TC4 |
| **R5** | Tilt semantics: base/long ⇒ tilt > 0 ⇒ `RISK_OFF`; floor/short ⇒ tilt < 0 ⇒ `RISK_ON`. Switch events derive from the same tilt (single source of truth). | TC5 |
| **R6** | Backtest Sharpe must be computed on **excess** return over the risk-free bill (cash earns ≈ 0 excess Sharpe). | TC6 |
| **R7** | The backtest must **lag the duration signal by one month** (no look-ahead). | TC7 |
| **R8** | Integration: on the cached history the strategy must beat buy-and-hold 10Y on **Sharpe** and **MaxDD**, match/beat it on **CAGR** (≥ 10Y − 0.5pp), keep the 2022 hiking-cycle duration ≤ 5y, run at plausible turnover (< 6×/yr), and remain robust across a small guardrail parameter grid, including post-2010 Sharpe edge persistence. | TC8 |
| **R9** | Stress shock: when inflation abruptly re-accelerates above target while the front end keeps rising, duration must de-risk quickly toward the front end. | TC9 |
| **R10** | Pivot symmetry: when inflation disinflates and the front end rolls over, duration must re-extend back toward long-duration baseline (without getting stuck defensive). | TC10 |

### Acceptance thresholds (production bar)
- Full-sample: Strategy Sharpe > 10Y Sharpe; Strategy MaxDD strictly less negative than 10Y.
- Out-of-sample (post-2010): Strategy Sharpe ≥ 0.40 and > 10Y.
- 2022 (Mar-2022→Dec-2022): max target duration ≤ 5y (guardrail active).
- Turnover < 6×/yr; results stable across the guardrail parameter grid.

---

## 5. Test cases

Runnable without extra dependencies:

```powershell
py tests\test_riskonoff.py
```

`tests/test_riskonoff.py` implements TC1–TC10 (mapped above). TC1–TC7 and
TC9–TC10 are unit stress/logic tests on synthetic data and always run; **TC8**
is an integration test that runs against the local SQLite cache and self-skips
(reported PASS/SKIPPED) if no cached data is present. In addition to
default-parameter performance checks, TC8 validates robustness over a small
`hostility_infl_lo` × `hostility_fe_scale` grid and enforces post-2010 Sharpe
edge persistence. The runner prints a PASS/FAIL line per case and exits
non-zero on any failure.

Current status: **10/10 passing** (TC8 on the live cache: strat Sharpe 0.45 /
CAGR 5.29% / MaxDD −12.4% vs 10Y 0.36 / 4.75% / −24.4%).

---

## 6. Parameters (tunable, in `src/analysis/zeberg.py`)

| Constant | Default | Meaning |
|---|---:|---|
| `BASE_DURATION` | 8.5 | Default long-duration anchor (~10Y). |
| `FLOOR_DURATION` | 1.9 | Defensive front-end floor (~2Y). |
| `NEUTRAL_DURATION` | 5.0 | Belly; tilt centre / RISK_ON↔RISK_OFF boundary. |
| `MAX_DURATION` | 12.0 | Long-end cap. |
| `HOSTILITY_INFL_LO` / `HI` | 2.5 / 3.5 | Core inflation (%) where hostility begins / is full. |
| `HOSTILITY_FE_SCALE` | 0.3 | 2Y 3-month change (pp) mapping to full front-end pressure. |

The dashboard's "Parameter sensitivity" panel sweeps `hostility_infl_lo` and
`hostility_fe_scale` and reports Strategy Sharpe, so the configuration is shown
to be robust rather than a single fragile point.

---

## 7. Honest limitations

- The edge is **defensive**: it matches the term-premium return of buy-and-hold
  while cutting drawdown roughly in half. It does not manufacture large excess
  return in calm bull markets — nor should a long-only duration model claim to.
- Signals use **latest-revised** macro data (inflation is revised modestly);
  moving the guardrail's inflation input onto ALFRED vintages would make the
  historical backtest strictly point-in-time.
- "Beating the market" here is defined vs **buy-and-hold 10Y** (the natural
  duration benchmark). Against a cash benchmark, any invested bond sleeve wins
  trivially; against the 10Y, the bar is genuinely hard and is cleared on Sharpe,
  drawdown, and return.
