"""Definitions of macro KPIs and treasury yield series.

Everything the dashboard tracks is declared here as data, so the analysis and
UI layers stay generic. Add or remove a series by editing these lists only.
"""

from __future__ import annotations

from dataclasses import dataclass, field


# --------------------------------------------------------------------------- #
# Categories & cycle roles
# --------------------------------------------------------------------------- #
class Category:
    GROWTH = "Growth & Activity"
    LABOR = "Labor Market"
    INFLATION = "Inflation & Prices"
    LEADING = "Leading Indicators"
    FINANCIAL = "Financial Conditions"
    CREDIT = "Credit & Spreads"
    MONETARY = "Monetary & Policy"
    HOUSING = "Housing"


CATEGORY_ORDER = [
    Category.GROWTH,
    Category.LABOR,
    Category.INFLATION,
    Category.LEADING,
    Category.FINANCIAL,
    Category.CREDIT,
    Category.MONETARY,
    Category.HOUSING,
]


@dataclass(frozen=True)
class Indicator:
    """A single macro KPI sourced from FRED.

    Attributes
    ----------
    series_id:
        FRED series identifier.
    name:
        Human readable label.
    category:
        One of ``Category.*``.
    transform:
        How to turn the raw level into the headline analytical value:
        ``"yoy"`` (year-over-year % change), ``"yoy_pct_pts"`` (year-over-year
        change in level, in points), ``"level"`` (use the level directly),
        ``"mom_ann"`` (month-over-month annualised %), ``"3m_change"``
        (3-month change in level).
    units:
        Short description of the transformed units, for display.
    higher_is_expansion:
        ``True`` when a rising value signals a stronger economy (pro-cyclical),
        ``False`` when a rising value signals weakness (counter-cyclical, e.g.
        unemployment, jobless claims, credit spreads).
    cycle_role:
        ``"leading"``, ``"coincident"`` or ``"lagging"`` — the indicator's
        position in the Zeberg sequencing hierarchy.
    inflationary:
        ``True`` for price/inflation gauges (used by the bond outlook engine).
    invert_for_score:
        When ``True`` the z-score sign is flipped so that "good for the
        economy" is always positive in the composite.
    description:
        One-line takeaway for a bond trader.
    meaning:
        Longer plain-English explanation of what the series measures, why it
        matters in the cycle, and how to read it.
    weight:
        Signal-quality / lead-time weight used when blending the series into its
        composite layer (higher = more predictive, e.g. the yield curve; lower
        for noisy series such as sentiment). Defaults to 1.0 (equal weight).
    """

    series_id: str
    name: str
    category: str
    transform: str
    units: str
    higher_is_expansion: bool
    cycle_role: str
    inflationary: bool = False
    description: str = ""
    meaning: str = ""
    weight: float = 1.0

    @property
    def invert_for_score(self) -> bool:
        return not self.higher_is_expansion

    @property
    def layer(self) -> str:
        """Zeberg composite layer: LEADING / COINCIDENT / LAGGING."""
        return {"leading": "Leading", "coincident": "Coincident",
                "lagging": "Lagging"}.get(self.cycle_role, "Coincident")


# --------------------------------------------------------------------------- #
# KPI universe
# --------------------------------------------------------------------------- #
INDICATORS: list[Indicator] = [
    # ---- Growth & activity -------------------------------------------------
    Indicator("INDPRO", "Industrial Production", Category.GROWTH, "yoy", "% YoY",
              higher_is_expansion=True, cycle_role="coincident", weight=1.2,
              description="Broad gauge of real output; contraction often coincides with recession.",
              meaning="Measures the real physical output of factories, mines and utilities. "
                      "Because production responds to demand in real time, it is a core "
                      "coincident indicator — when its year-over-year growth crosses below zero "
                      "it typically confirms that a contraction is already underway rather than "
                      "merely approaching."),
    Indicator("RSAFS", "Retail Sales", Category.GROWTH, "yoy", "% YoY",
              higher_is_expansion=True, cycle_role="coincident",
              description="Consumer demand pulse; weakening sales pressure growth and yields lower.",
              meaning="Total receipts of retail stores. Consumption is ~70% of US GDP, so retail "
                      "sales are a direct read on household demand. Slowing nominal and real sales "
                      "growth signals the consumer is retrenching, which drags coincident activity "
                      "down and tends to pull yields lower as growth expectations fade."),
    Indicator("PCEC96", "Real Personal Consumption", Category.GROWTH, "yoy", "% YoY",
              higher_is_expansion=True, cycle_role="coincident",
              description="Core engine of GDP; momentum here drives the coincident cycle read.",
              meaning="Inflation-adjusted consumer spending — the single largest component of GDP. "
                      "Its trend defines the coincident cycle: sustained deceleration means the "
                      "economy's main engine is losing power, a precondition for recession."),
    Indicator("W875RX1", "Real Personal Income ex-Transfers", Category.GROWTH, "yoy", "% YoY",
              higher_is_expansion=True, cycle_role="coincident",
              description="One of the NBER recession-dating series; income stall precedes downturns.",
              meaning="Household income excluding government transfer payments, adjusted for "
                      "inflation. It is one of the four series the NBER uses to date recessions. "
                      "Stripping out transfers isolates income earned from productive activity, so "
                      "a stall here is an early, high-quality sign the expansion is ending."),

    # ---- Labor market ------------------------------------------------------
    Indicator("PAYEMS", "Nonfarm Payrolls", Category.LABOR, "yoy", "% YoY",
              higher_is_expansion=True, cycle_role="coincident",
              description="Hiring trend; deceleration is a classic late-cycle warning.",
              meaning="Total number of paid US workers ex-farming. Employment is a coincident "
                      "variable — firms adjust headcount with a lag, so payrolls often stay firm "
                      "even after leading indicators have rolled over. Watch the growth rate, not "
                      "the level: decelerating hiring is the classic late-cycle tell."),
    Indicator("UNRATE", "Unemployment Rate", Category.LABOR, "yoy_pct_pts", "pp YoY",
              higher_is_expansion=False, cycle_role="lagging",
              description="Rising unemployment (Sahm-style) confirms contraction; bullish for bonds.",
              meaning="Share of the labor force without a job and actively looking. It is a "
                      "lagging indicator: unemployment usually bottoms and starts rising only "
                      "after a recession has begun. A rise of ~0.5pp off the lows (the Sahm rule) "
                      "has historically confirmed recessions — and coincides with bond rallies as "
                      "the market prices in rate cuts."),
    Indicator("ICSA", "Initial Jobless Claims", Category.LABOR, "mom3_ann", "% 3m ann",
              higher_is_expansion=False, cycle_role="leading", weight=1.3,
              description="High-frequency labor stress gauge; upturns lead recessions.",
              meaning="Weekly count of new unemployment-benefit filings — the most timely labor "
                      "signal available. Because layoffs begin before the broad labor market "
                      "weakens, a sustained uptrend in claims is a leading warning that tends to "
                      "precede recessions by several months."),
    Indicator("AWHMAN", "Avg Weekly Hours, Mfg", Category.LABOR, "yoy", "% YoY",
              higher_is_expansion=True, cycle_role="leading",
              description="Employers cut hours before headcount; a leading labor signal.",
              meaning="Average hours worked per week in manufacturing. Employers trim overtime and "
                      "hours before they cut jobs, so this is a leading labor-market indicator and "
                      "a component of the Conference Board's LEI. Falling hours flag softening "
                      "demand ahead of payroll declines."),

    # ---- Inflation & prices (LAGGING — confirms, does not lead) -----------
    Indicator("CPIAUCSL", "CPI (Headline)", Category.INFLATION, "yoy", "% YoY",
              higher_is_expansion=True, cycle_role="lagging", inflationary=True,
              description="Headline consumer inflation; drives term premium and Fed reaction.",
              meaning="Year-over-year change in the consumer price index. Inflation is a LAGGING "
                      "variable — it peaks late in the expansion and often keeps falling well into "
                      "a downturn. In the Zeberg framework it confirms the cycle's aftermath; it "
                      "should not be used to identify the current phase. For bonds it drives the "
                      "Fed's reaction function and the inflation term premium."),
    Indicator("CPILFESL", "Core CPI", Category.INFLATION, "yoy", "% YoY",
              higher_is_expansion=True, cycle_role="lagging", inflationary=True,
              description="Sticky underlying inflation the Fed watches most closely.",
              meaning="CPI excluding volatile food and energy. It captures the 'sticky' trend in "
                      "prices and is what the Fed leans on for the underlying inflation picture. "
                      "As a lagging series it responds only after growth has already turned."),
    Indicator("PCEPILFE", "Core PCE", Category.INFLATION, "yoy", "% YoY",
              higher_is_expansion=True, cycle_role="lagging", inflationary=True,
              description="The Fed's preferred inflation target measure (2% goal).",
              meaning="Core personal-consumption-expenditures price index — the Fed's official "
                      "target gauge (2% goal). Broader and more slowly-moving than CPI. Being "
                      "lagging, a cooling core PCE typically confirms weakening demand that leading "
                      "indicators flagged months earlier, and clears the way for rate cuts."),
    Indicator("T10YIE", "10Y Breakeven Inflation", Category.INFLATION, "level", "%",
              higher_is_expansion=True, cycle_role="leading", inflationary=True,
              description="Market-implied inflation; direct driver of nominal long yields.",
              meaning="The inflation rate implied by the gap between 10Y nominal Treasuries and "
                      "10Y TIPS — i.e. what the market expects inflation to average over 10 years. "
                      "Unlike realized inflation this is forward-looking (leading). It feeds "
                      "directly into nominal long yields: rising breakevens lift the long end, "
                      "falling breakevens support duration."),

    # ---- Leading indicators ------------------------------------------------
    Indicator("PERMIT", "Building Permits", Category.LEADING, "mom3_ann", "% 3m ann",
              higher_is_expansion=True, cycle_role="leading", weight=1.2,
              description="Interest-sensitive forward activity; turns down early in slowdowns.",
              meaning="Authorizations to build new housing — activity that will occur months in "
                      "the future, making it a classic leading indicator (and an LEI component). "
                      "Housing is the most interest-rate-sensitive sector, so permits roll over "
                      "early when financial conditions tighten, well ahead of the broad economy."),
    Indicator("UMCSENT", "U. Michigan Consumer Sentiment", Category.LEADING, "level", "index",
              higher_is_expansion=True, cycle_role="leading", weight=0.7,
              description="Household confidence; low readings flag demand risk.",
              meaning="Survey of household attitudes about their finances and the economy. "
                      "Confidence shapes future spending decisions, so it leads actual "
                      "consumption. Depressed readings warn that demand is at risk even while "
                      "current spending data still look healthy."),
    Indicator("T10Y3M", "Yield Curve 10Y-3M", Category.LEADING, "level", "pp",
              higher_is_expansion=True, cycle_role="leading", weight=1.6,
              description="Best single recession predictor; inversion warns of contraction.",
              meaning="The spread between 10-year and 3-month Treasury yields. The most reliable "
                      "single recession predictor in the data: when it inverts (goes negative) the "
                      "market is signalling that policy is too tight and growth will slow. "
                      "Inversions have preceded every US recession since the 1960s, typically by "
                      "6-18 months — the archetypal Zeberg leading signal."),
    Indicator("ACDGNO", "New Orders: Durable Goods", Category.LEADING, "mom3_ann", "% 3m ann",
              higher_is_expansion=True, cycle_role="leading", weight=1.1,
              description="Business capex intentions; leads the manufacturing cycle.",
              meaning="New orders for long-lived manufactured goods (ex-defense/aircraft noise). "
                      "Orders precede production and shipments, so this leads the manufacturing "
                      "cycle and reflects business capital-spending intentions. Weakening orders "
                      "signal firms are pulling back before output actually falls."),

    # ---- Financial conditions (LEADING) -----------------------------------
    Indicator("NFCI", "Chicago Fed Financial Conditions", Category.FINANCIAL, "level", "index",
              higher_is_expansion=False, cycle_role="leading", weight=1.2,
              description="Positive = tighter-than-average conditions, a headwind to growth.",
              meaning="A composite of 100+ money-market, debt, equity and shadow-banking measures. "
                      "Zero is the historical average; positive means conditions are TIGHTER than "
                      "average (a growth headwind), negative means looser. Financial conditions "
                      "lead the real economy, so tightening here warns of slowdown ahead."),
    Indicator("STLFSI4", "St. Louis Fed Financial Stress", Category.FINANCIAL, "level", "index",
              higher_is_expansion=False, cycle_role="leading",
              description="Systemic stress gauge; spikes coincide with flight-to-quality bond rallies.",
              meaning="Measures stress in the financial system from yields, spreads and "
                      "volatility. Zero is normal; positive readings mean elevated stress. Spikes "
                      "accompany credit events and flight-to-quality episodes, when investors rush "
                      "into Treasuries and long-bond yields fall sharply."),

    # ---- Credit & spreads (LEADING) ---------------------------------------
    Indicator("BAMLH0A0HYM2", "High Yield OAS", Category.CREDIT, "level", "%",
              higher_is_expansion=False, cycle_role="leading", weight=1.2,
              description="Widening HY spreads signal rising default risk and late-cycle stress.",
              meaning="Option-adjusted spread of US high-yield ('junk') bonds over Treasuries — "
                      "the extra yield investors demand to hold risky corporate credit. It is a "
                      "sensitive leading gauge of financial stress: widening spreads mean the "
                      "market is pricing rising default risk, which historically precedes "
                      "equity drawdowns and recessions."),
    Indicator("BAA10Y", "Baa Corporate - 10Y Spread", Category.CREDIT, "level", "pp",
              higher_is_expansion=False, cycle_role="leading",
              description="Investment-grade risk premium; a broad credit-cycle barometer.",
              meaning="Spread of Moody's Baa (lowest investment-grade) corporate yields over the "
                      "10Y Treasury. A broad barometer of the credit cycle and corporate risk "
                      "premium. Widening indicates deteriorating credit conditions that lead the "
                      "real economy lower."),

    # ---- Monetary & policy -------------------------------------------------
    Indicator("FEDFUNDS", "Effective Fed Funds Rate", Category.MONETARY, "level", "%",
              higher_is_expansion=True, cycle_role="lagging",
              description="Policy stance; the anchor for the short end of the curve.",
              meaning="The Fed's policy rate — the anchor for the entire short end of the yield "
                      "curve. Policy is set in reaction to lagging data (inflation, employment), "
                      "so the funds rate itself lags the cycle: the Fed is usually still tight (or "
                      "only beginning to cut) as recession sets in, which is why it 'appears "
                      "behind the curve.'"),
    Indicator("M2SL", "M2 Money Supply", Category.MONETARY, "yoy", "% YoY",
              higher_is_expansion=True, cycle_role="leading",
              description="Liquidity impulse; contraction is a strong disinflationary signal.",
              meaning="Broad money supply (cash, deposits, money-market funds). The change in M2 "
                      "is a liquidity impulse that leads activity and inflation. Outright "
                      "contraction in M2 — historically rare — is a powerful disinflationary and "
                      "growth-negative signal, supportive for bonds."),
    Indicator("WALCL", "Fed Balance Sheet", Category.MONETARY, "yoy", "% YoY",
              higher_is_expansion=True, cycle_role="leading",
              description="QE/QT flow; expansion suppresses term premium and long yields.",
              meaning="Total assets held by the Federal Reserve. Growth (QE) injects reserves and "
                      "suppresses the term premium, pushing long yields down; shrinkage (QT) does "
                      "the reverse. The flow of this balance sheet is a key driver of long-end "
                      "supply/demand and financial conditions."),

    # ---- Housing (LEADING) -------------------------------------------------
    Indicator("HOUST", "Housing Starts", Category.HOUSING, "mom3_ann", "% 3m ann",
              higher_is_expansion=True, cycle_role="leading", weight=1.2,
              description="Most rate-sensitive sector; leads the broad cycle by several months.",
              meaning="Number of new residential construction projects begun. Housing is the most "
                      "interest-rate-sensitive part of the economy and reliably leads the broad "
                      "cycle: starts turn down early when rates bite and turn up early when policy "
                      "eases, making them a premier leading indicator."),
    Indicator("MORTGAGE30US", "30Y Mortgage Rate", Category.HOUSING, "level", "%",
              higher_is_expansion=False, cycle_role="coincident",
              description="Transmission of policy to the real economy via housing affordability.",
              meaning="Average 30-year fixed mortgage rate — how monetary policy is transmitted to "
                      "households. Higher mortgage rates erode affordability and choke housing "
                      "demand, cooling the most cyclical sector. It moves broadly with long "
                      "Treasury yields plus a spread."),
]


INDICATOR_BY_ID: dict[str, Indicator] = {ind.series_id: ind for ind in INDICATORS}


# --------------------------------------------------------------------------- #
# Treasury yield curve (FRED daily constant-maturity series)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class YieldPoint:
    series_id: str
    label: str
    maturity_years: float


YIELD_CURVE: list[YieldPoint] = [
    YieldPoint("DGS1MO", "1M", 1 / 12),
    YieldPoint("DGS3MO", "3M", 0.25),
    YieldPoint("DGS6MO", "6M", 0.5),
    YieldPoint("DGS1", "1Y", 1),
    YieldPoint("DGS2", "2Y", 2),
    YieldPoint("DGS3", "3Y", 3),
    YieldPoint("DGS5", "5Y", 5),
    YieldPoint("DGS7", "7Y", 7),
    YieldPoint("DGS10", "10Y", 10),
    YieldPoint("DGS20", "20Y", 20),
    YieldPoint("DGS30", "30Y", 30),
]

YIELD_BY_ID: dict[str, YieldPoint] = {yp.series_id: yp for yp in YIELD_CURVE}


# Curve spreads worth tracking explicitly.
CURVE_SPREADS: list[dict] = [
    {"id": "T10Y2Y", "label": "10Y - 2Y", "recession_signal": "inversion"},
    {"id": "T10Y3M", "label": "10Y - 3M", "recession_signal": "inversion"},
]


# Complementary market series pulled from yfinance (non-FRED context).
MARKET_TICKERS: dict[str, str] = {
    "^GSPC": "S&P 500",
    "^MOVE": "MOVE Index (Rate Vol)",
    "DX-Y.NYB": "US Dollar Index",
    "GC=F": "Gold",
    "CL=F": "Crude Oil (WTI)",
    "HG=F": "Copper",
}
