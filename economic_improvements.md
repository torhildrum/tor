# Data & Analysis Improvements — Macro Cycle Dashboard

*Reviewer perspective: a US-rates trader / macro economist at a hedge fund. These
ten items concern the **existing data and analytical methodology** — where the
current signals are biased, laggy, or not decision-grade for real money. They are
prioritised roughly by impact on a live trading process.*

---

## 1. Replace full-sample z-scores with point-in-time rolling z-scores in the KPI scan
The headline KPI table (`src/analysis/quant.py::_zscore`) standardises each series
against the mean and standard deviation of its **entire** loaded history. This is
look-ahead biased and non-stationary: the mean is dragged around by structural
breaks (post-GFC ZIRP, the 2021–23 inflation spike, COVID), so a "+1.5σ" print
today is measured against a distribution that never existed in real time. The
Zeberg composite already does this correctly (`zeberg.py::_rolling_z`, 120-month
window). **Apply the same trailing rolling/expanding z-score to the KPI table and
to `signal_score`** so every number on the dashboard is what a trader would
actually have seen on the date in question.

## 2. Use vintage (point-in-time) data for anything historical or backtested
The app pulls the **latest revised** FRED values and applies them across all of
history. PAYEMS, INDPRO, retail sales, GDP components and the LEI inputs are
heavily revised — often by amounts large enough to flip a turning point. The
Zeberg switch-event history and any implied track record are therefore
contaminated by information that wasn't available when the signal fired. **Source
first-release / vintage data via ALFRED** (FRED's archival API) for any series
used to construct or validate historical regime calls. Live "current read" can
stay on revised data, but backtests must be point-in-time.

## 3. Calibrate recession probability instead of hand-scoring it
Both `business_cycle._recession_probability` and `zeberg._recession_probability`
are arbitrary additive point systems (curve `< 0` → `+40`, claims rising → `+15`,
phase floors of 70/40/20, etc.). These are not probabilities — they are not
calibrated against realised NBER recessions and the two engines disagree. **Fit a
proper model**: an Estrella–Mishkin probit on the 10Y–3M spread (the canonical
12-month-ahead recession model), or a dynamic-factor Markov-switching model, and
report a genuine calibrated probability with a reliability/Brier check. The
current "90%" needs to mean something a risk committee can trust.

## 4. Shorten the growth-rate transforms on leading indicators
Most series use a 12-month YoY transform (`transform="yoy"`). YoY embeds a ~6-month
average lag and heavily smooths inflection points — the opposite of what you want
from a *leading* block trying to catch turns early. For permits, claims, new
orders, hours and sentiment, **use 3m/3m annualised or short-window momentum
(and/or a diffusion index across the leading set)**. Keeping YoY on the leading
composite structurally delays the Iceberg signal the whole framework is built to
catch.

## 5. Weight composites by lead time and signal quality, not equally
`build_composite` takes a simple equal-weighted mean of each layer's z-scores. But
the components have very different lead times and information ratios: the yield
curve leads ~12m, claims ~3m, permits ~6m, sentiment is noisy. Equal weighting
blends signals that peak at different horizons and lets a low-quality series
outvote a high-quality one. **Weight by historical predictive power** (correlation
to forward growth / hit-rate) or extract the **first principal component** of each
block — which is what the Conference Board LEI and CFNAI actually do — instead of
a naive average.

## 6. Add real-yield and term-premium decomposition to the long-end view
The long-end engine (`bond_outlook._long_end_view`) keys off growth momentum and
breakevens, but a rates trader decomposes the 10Y into **real yield + inflation
breakeven + term premium**. The dashboard has no term-premium series (e.g. ACM /
Kim–Wright, available on FRED as `THREEFYTP10`) and no real yield (`DFII10`,
`DFII5`). Without them the model can't distinguish a growth-driven selloff from a
term-premium/supply-driven one — which call for opposite trades. **Add real yields
and a term-premium estimate and decompose the nominal 10Y explicitly.**

## 7. Reframe the inflation score around the 2% target, not deviation-from-history
`compute_inflation_score` blends 0.6×(full-sample level z) + 0.4×(6m momentum).
The level z-score of CPI/PCE YoY over a 1995+ window is dominated by the 2021–23
spike, which biases the reading for years afterward. For policy-path work the
relevant question is **level vs the Fed's 2% objective** and **momentum/surprise**,
not distance from a historical mean. **Express inflation as a gap to target plus a
separate trend/acceleration term**, and ideally versus survey/market expectations
rather than realised history.

## 8. Ground the curve-shape call in the observed curve and standardise the slope measure
`bond_outlook._curve_shape` infers bull/bear steepener/flattener purely from the
*model's* short vs long score difference, then annotates it with `T10Y2Y` — while
the portfolio and cycle engines slope off `T10Y3M`. That's two different curve
definitions in one product and a curve call untethered from the actual curve.
**Standardise on one primary slope**, and derive the shape expectation from
**observed curve dynamics and forward-implied moves** (what the forwards already
price), so the "bull flattener" label reflects the market, not just the internal
scores.

## 9. Compute true carry & roll-down instead of hardcoded yield-change multipliers
The portfolio's illustrative 12m return (`bond_portfolio._est_return`) is
`carry − duration × Δyield` with **fixed magic multipliers** (0.40 / 0.35 / 0.45)
applied to the outlook score, and there is no roll-down term at all. Carry + roll
down a positively-sloped curve is the single most important driver of relative
value across the 3–10y / 10–20y / 20y+ buckets. **Compute carry and roll-down per
tenor directly from the live curve** (forward rates, roll to the next lower point)
so the expected-return ranking is real rather than a scaled heuristic.

## 10. Handle data staleness, mixed frequencies and signal uncertainty explicitly
Composites `ffill(limit=3)` across mixed daily/weekly/monthly/quarterly series, so
a stale monthly print can dominate a "current" read with no flag, and the "current
Zeberg read" mixes observations of very different vintages. The `confidence` field
in `CycleState` is a single dispersion heuristic with no statistical meaning.
**Recommend:** (a) surface each input's as-of date and down-weight stale series in
the composite; (b) attach genuine confidence bands to the composites via
block-bootstrap / sub-sampling; (c) display the **historical hit-rate** of each
regime signal (how often an Iceberg/RISK_OFF actually preceded a bond rally and by
how much), so users see reliability, not just a point estimate.

---

*Net: the framework and narrative are strong, but the numbers are not yet
decision-grade. Fixing look-ahead bias (#1, #2), calibrating the probability (#3),
sharpening the leading block (#4, #5) and adding real-yield/carry mechanics (#6,
#9) would move this from an educational visualiser toward something a desk could
lean on.*
