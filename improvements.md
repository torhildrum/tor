# New Features & Data Ideas — Macro Cycle Dashboard

*Reviewer perspective: a US-rates trader / macro economist at a hedge fund. These
ten items are **new capabilities and datasets** (beyond fixing the existing
analytics) that would turn the dashboard from a cycle visualiser into a working
part of a trading process.*

---

## 1. Market-implied policy path (Fed funds / SOFR futures & OIS)
Add the **market-priced rate path** from Fed funds futures / SOFR futures / OIS
(CME FedWatch-style). The dashboard's front-end view is currently an internal
opinion with nothing to trade against. The edge is **model vs. market**: overlay
the model's implied cut/hike path on what's priced and flag where the desk
disagrees with the curve. This is the single most valuable addition for a rates
trader.

## 2. Positioning & flow data (COT, dealer positions, fund flows, TIC)
Ingest **CFTC Commitments of Traders** net-spec positioning in Treasury futures,
**primary-dealer positions**, ETF/fund flows (TLT, IEF, AGG), and **TIC** foreign
flows. Sentiment and cycle calls are far more actionable when you know whether the
trade is crowded. Surface a "positioning z-score" per tenor to spot contrarian
setups and squeeze risk.

## 3. Treasury supply & auction analytics
Add the **auction calendar**, quarterly refunding announcements, coupon sizes,
bid-to-cover, and tail/stop-through history. Supply is a direct, schedulable
driver of the long end and term premium. A "supply pressure" panel (net issuance
vs. Fed run-off vs. demand) would materially improve the long-end and
curve-shape calls.

## 4. Strategy backtest & signal track record
Turn the Zeberg RISK_ON/OFF rotator into a full **backtest**: simulate being long
duration (e.g. TLT / 10Y futures) in RISK_OFF and short/neutral in RISK_ON, and
report equity curve, Sharpe, hit-rate, max drawdown, and average lead time from
Iceberg to recession. The current switch table (`tab_zeberg`) only shows yields
±1y — extend it into a proper performance page so users can judge whether the
signal has actually made money.

## 5. Relative-value trade-idea generator
Generate **executable trade structures** from the regime read: DV01-neutral curve
steepeners/flatteners (2s10s, 5s30s), butterflies (2s5s10s), and breakeven trades
(nominal vs. TIPS), each with the spread's z-score vs. history plus suggested
entry / target / stop. Traders execute *spreads and structures*, not "long-end
bias: lower yields" — this bridges the outlook to the blotter.

## 6. Scenario & stress-test engine ("what-if")
Interactive sliders/presets — "Fed cuts 100bp", "hard landing", "inflation
re-accelerates", "term premium +50bp" — that reprice each duration bucket and the
whole portfolio via DV01 and convexity, with a Monte-Carlo fan of rate paths. This
lets the desk size positions to a thesis and see tail outcomes, which the current
static allocation cannot.

## 7. Global rates context (Bunds, JGBs, Gilts, global policy rates)
US Treasuries trade in a **global** context. Add 10Y Bund, JGB and Gilt yields,
UST–Bund / UST–JGB spreads (FX-hedged where relevant), and a global central-bank
policy-rate tracker. Cross-market relative value and global liquidity are major
drivers of the US long end and are currently absent.

## 8. Alerting & monitoring (threshold triggers)
Add configurable **alerts** (email / Slack / webhook) for events that matter:
Iceberg triggers, curve un-inverts, a KPI z-score breaches a threshold, recession
probability crosses 50%, or an auction tails. A trader shouldn't have to keep the
tab open — the dashboard should push the moment the regime or a key level flips.

## 9. Portfolio risk analytics (DV01, key-rate duration, convexity, VaR)
The portfolio tab shows weights and a rough effective duration only. Add
**DV01, key-rate durations, convexity, dollar P&L per 1bp**, and a simple VaR /
expected-shortfall estimate for the recommended allocation. Position sizing and
risk budgeting are impossible without these — they are the minimum a desk needs to
put on the trade.

## 10. Higher-frequency nowcasting & activity data
Complement the laggy monthly FRED series with **nowcasts and high-frequency
data**: Atlanta Fed GDPNow / NY Fed Nowcast, the Weekly Economic Index (WEI), a
real-time Sahm-rule gauge, ISM/PMI new-orders, and optionally an NLP news/Fedspeak
sentiment feed. This gives a genuinely current cyclical pulse instead of one built
on data that is weeks-to-months old, which is where the leading-indicator edge
lives.

---

*Prioritisation for a rates desk: start with #1 (market-implied path), #4
(backtest / track record) and #9 (risk analytics) — those make the tool
trade-ready. #2, #3 and #5 add genuine alpha sources; #6–#8 and #10 round it into
a daily-use platform.*
