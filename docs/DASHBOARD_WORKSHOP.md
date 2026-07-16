# Financial Dashboard Workshop

Working design for restoring flexible CPOR analysis and adding a forward-looking
portfolio financial workspace. This document records the researched direction and the
choices that still need owner confirmation before implementation.

## What the legacy CPOR page actually did

The PBIX CPOR page contains one hotel table and three slicers: month, year, and
`MasterData.description`. The selected description filters the dollar numerator, while
`Occ Rooms Act (no comp)` explicitly removes the description filter. That produces a
CPOR for whichever financial line the user selects.

The table columns were:

- Hotel
- Budget dollars and Budget CPOR
- Actual/Forecast dollars and Actual/Forecast CPOR
- Dollar variance and CPOR variance
- Occupied rooms

The live ProfitSword store currently contains 796 distinct item tags and 693 distinct
descriptions. Descriptions are not unique. For example, Cleaning Supplies and
Operating Supplies occur under multiple item tags and departments. The new selector
must use `item_tag` as identity and show description as a human-readable label.

## Recommended CPOR Explorer

Restore the old flexibility as a purpose-built explorer rather than a single dropdown.

### Controls

- Searchable multi-select item picker.
- Group common items into Rooms, Food and Beverage, Administrative and General,
  Sales and Marketing, Repairs and Maintenance, and Other when a reliable mapping is
  available.
- Default curated favorites, with a Show all ProfitSword items option.
- Selected-item chips showing both description and item tag.
- Period and hotel filters shared with the rest of the dashboard.
- Optional single-item mode for clean comparison and multi-item mode for a custom cost
  basket.

### Table

| Hotel | Current $ | Current CPOR | Budget $ | Budget CPOR | Variance $ | Variance CPOR | Prior year CPOR | Occupied rooms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|

Current follows the certified-actual versus open-forecast period rule already built.
Budget uses budget expenses divided by budget occupied rooms. Prior year uses actual
expenses and actual occupied rooms.

### Guardrails

- Warn when a user selects a total and one of its component accounts together. Without
  a ProfitSword hierarchy mapping, adding both would double count.
- Keep revenue and statistical items available under Show all, but make amount-bearing
  expense items the default catalog.
- Never identify an item by description alone.
- Show missing budget or occupied-room inputs as unavailable, not zero performance.

### Required contracts

- `vw_financial_item_catalog`: stable item tag, description, account number, amount or
  statistic type, total/detail hint, and hotel coverage.
- `GET /api/v1/financial-items`: searchable catalog with favorites and filters.
- `GET /api/v1/cpor`: period, hotel, and repeated item-tag parameters returning the
  comparison table above.

## Recommended Forward Outlook

Add an Outlook tab separate from the monthly Scorecard. The Scorecard answers how the
hotels performed for one accounting month. Outlook answers where the portfolio is
heading.

### Horizon choices

Use four clear horizon buttons:

1. Next 3 months, recommended default for operating action.
2. Rest of year, open months through December.
3. Full-year projection, certified actual months plus forecast open months.
4. Rolling 12 months, a later enhancement once next-year forecast coverage is loaded
   consistently.

The next-three-month view matches common hotel forecast reporting. Oracle Hospitality
documents a three-month forecast based on room nights, room revenue, and average rate.
AFP recommends a constant rolling horizon because a year-end-only view becomes less
useful late in the year.

### Executive summary

- Projected total revenue versus budget, dollars and percent.
- Projected GOP versus budget, dollars and percent.
- Projected GOP margin versus budget, percentage-point variance.
- Rooms sold and CPOR versus budget.
- ADR, occupancy, RevPAR, and TrevPAR when the required room-availability and STR inputs
  are validated.
- Count of hotels projected below budget and the total portfolio shortfall.

### Main visual

A monthly combo chart should show:

- Certified actual months as solid values.
- Forecast open months as a distinct forecast pattern.
- Budget as an outline or reference line.
- A clear accounting-close boundary.
- Revenue and GOP views switchable without changing the horizon.

This follows IBCS guidance to use consistent scenario notation and reserve red and
green for favorable and unfavorable variances.

### Portfolio action table

Rank hotels by projected GOP shortfall, not alphabetically. Suggested columns:

| Hotel | Revenue vs budget | GOP vs budget | GOP margin variance | CPOR variance | OTB room pickup | Status |
|---|---:|---:|---:|---:|---:|---|

Status should be based on transparent rules:

- On track: revenue and GOP projection meet budget.
- Margin risk: revenue meets budget but GOP or margin misses.
- Revenue risk: revenue projection misses budget.
- Critical: both revenue and GOP miss by an agreed materiality threshold.

The existing booking-pace snapshot should appear as context, not as a substitute for
the financial forecast. It explains whether group room demand is building or eroding.

### Drilldown

Selecting a hotel should open a monthly P&L variance table from total revenue through
GOP. The first useful expense breakdown is Rooms expense, Rooms labor, and the largest
other unfavorable line-item variances. A later waterfall can explain the bridge from
budget GOP to projected GOP.

## Research basis

- HFTP's USALI summary operating statement presents current-period and year-to-date
  Actual, Forecast/Budget, and Prior Year together, with revenue and expense ratios:
  <https://www.hftp.org/downloads/documents/usali/resources/usali11_resources_collection.pdf>
- AFP describes a rolling forecast as maintaining a constant future horizon rather
  than shrinking toward calendar year end:
  <https://www.afponline.org/docs/default-source/default-document-library/pub/2015-fp-a-guide-to-implementing-rolling-forecasts-1.pdf>
- AFP's period-close checklist recommends forecast updates such as 3+9, 6+6, and 9+3,
  plus comparisons to budget, prior year, and prior forecast:
  <https://www.afponline.org/training-resources/resources/articles/Details/the-fp-a-checklist-for-period-end-closing>
- IBCS recommends consistent visual notation for actual, budget, forecast, and prior
  year, with red and green reserved for variances:
  <https://www.ibcs.com/resource/top-and-bottom-5-of-international-business-communication-standards/>
- Oracle Hospitality includes three-month, yearly, future-occupancy, and reservation
  pace reports, reinforcing the value of both near-term and longer horizons:
  <https://docs.oracle.com/en/industries/hospitality/opera-cloud/23.5/ocsuh/c_reports_forecast.htm>
- HotelData's ProfitSword-based profitability reporting compares Q2-Q4 forecast to
  budget using ADR, occupancy, RevPAR, TrevPAR, and GOP margin:
  <https://hoteldata.com/reports/q1-2026-profit-report/>

## Selected direction

Owner review selected all three concepts with a major Outlook adjustment:

- Lead with all 11 active hotels instead of a portfolio-wide result.
- Open on a directly selectable month and allow expansion to the next three months,
  rest of year, or full year from any selected starting month.
- Show performance month by month so a problem period is immediately visible, and
  make each hotel-month cell open that exact period.
- Treat forecast freshness as a separate signal. A favorable forecast is not trusted
  automatically when the GM has not refreshed it.
- Make hotel names clickable from Outlook, Portfolio Risk, and CPOR.
- Use one hotel workspace for monthly performance, P&L line-item detail, forecast
  hygiene, future STR context, and future operating notes.
- Show actual or forecast dollars, budget dollars, dollar variance, GOP margin,
  occupied rooms, and CPOR inside hotel detail. Percentage variance alone is not an
  adequate drilldown.
- Reserve revenue-call transcript notes and monthly executive-report notes for stage
  two, while defining their place in the hotel workspace now.

The mock uses more than 7 days without a detected forecast change as a warning and
more than 14 days as stale. These are workshop defaults, not finalized policy.

ProfitSword's monthly rows do not currently provide a verified GM update timestamp.
If the source cannot provide one, freshness can be measured without retaining prior
forecast versions. A small control record per hotel and forecast month can hold a
content hash, `last_seen_at`, and `last_changed_at`. Each ingest updates `last_seen_at`
and changes `last_changed_at` only when the normalized forecast content changes. This
detects likely staleness but does not prove which user made an update.

## Approved delivery packages

### Data prerequisite

The current local financial store contains 2024 and 2025 monthly scenarios. Before the
Outlook page is built, load 2026 actual, budget, and primary forecast for all hotels.
Do not infer June certification from the calendar. Keep June open until accounting
confirms it, then use the existing period-status control. A rolling-12 horizon also
requires consistent 2027 forecast coverage.

1. CPOR-EXPLORER: item catalog, selectable CPOR query, API, and restored UI.
2. OUTLOOK-MATRIX: current-year refresh, active-hotel scope, forecast-freshness state,
   and month-by-month revenue and GOP variance matrix.
3. HOTEL-WORKSPACE: bookmarkable hotel detail, P&L line-item drilldown, forecast
   hygiene, and booking-pace context.
4. CONTEXT-NOTES: stage-two reviewed imports for revenue-call and monthly executive
   notes, attached to hotel and reporting period.

## Interactive mockups

The Flask app now serves three interactive, illustrative concepts at `/mockups`:

1. Hotel Outlook with all 11 active hotels, a selectable starting month, monthly
   variance cells, forecast-freshness warnings, and One month, Next 3 months, Rest of
   year, and Full year horizons.
2. Portfolio Risk with a hotel heatmap and projected-gap concentration.
3. CPOR Explorer with searchable, multi-select financial items and hotel comparison.

Clicking a month cell opens that exact hotel-month. The shared detail workspace has a
12-month navigator and table with actual or forecast, budget, and variance dollars.
Its P&L tab is part of the approved stage-one structure. STR and Notes tabs are visible
placeholders so the later sources have a defined destination without implying that
data is loaded.

Browser-rendered reference images are saved in `docs/mockups`. These mockups are for
layout and workflow decisions only. Their figures are not sourced from the production
database and must not be used for operating decisions.

## Defaults carried into implementation

1. CPOR opens with a curated Favorites list and keeps Show all available.
2. Outlook opens on One month and can expand from the selected month to Next 3 months,
   Rest of year, or Full year.
3. Outlook lists all active hotels; Portfolio Risk uses combined risk status for
   triage rather than hiding hotels behind a portfolio total.
4. Forecast freshness remains visible beside financial status and is never folded
   invisibly into the performance score.

## Final operating decisions

- Active hotels are FFA, FFC, HH2, HMB, HWJ, JHW, LKP, MRI, PPK, SHA, and WIN.
- The matrix keeps percentages for fast scanning and uses dollar values in hotel
  detail.
- Outlook opens on the current calendar month.
- Forecasts for the current month and following two months are expected every
  Thursday. After 14 days without a detected content change, the dashboard requests
  confirmation rather than claiming that a GM failed to update.
- Implementation order is Hotel Outlook and core detail, then CPOR Explorer, then
  Portfolio Risk.


## Owner direction 2026-07-15: organize the dashboard by cadence

Live review of the running dashboard produced the clearest statement yet of what
the owner wants. The dashboard should be organized around three operating
rhythms, not around data sources or legacy Power BI pages.

### Daily pulse (new, highest value)

The owner's daily question is: how many rooms did we sell last night, at what
rate, and how does that compare to forecast and budget. The model is the
ProfitSword Room Stats report: per hotel and day, available rooms, occupied
rooms, occupancy %, ADR, RevPAR, and rooms revenue, each against primary
forecast and budget with variances. The default view is last night (and maybe
the trailing few days), not the whole month; the month grid is the drilldown
when a night looks wrong.

Backend prerequisite: the ProfitSword `daily_extended` endpoint is configured
but unused. Its payload shape must be confirmed against a live pull, then a
daily fact table added (same scenario-stamping approach as monthly). Comparing
actual vs forecast daily requires pulling both datasets at day grain.

### Weekly market view (STR tab)

STR is a weekly rhythm and deserves its own tab. `fact_market` already holds
weekly index rows for all 13 properties (June 2025 forward). The owner's revenue
manager has a tool built on this data that the team uses for diagnosis; the
owner is getting a copy, and the tab design should follow it rather than be
invented fresh. Intent: show how every hotel is doing on index at a glance and
expose trends, now connectable to the financial data for cause-and-effect
reading.

### Monthly outlook (built, becomes the anchor for month-scale questions)

The Hotel Outlook matrix plus hotel drilldown reviewed well and stays as the
month-grain view. Confirmed changes from the live review: it should be the
landing page, the one-month horizon wastes width, the legacy Scorecard, CPOR,
Rooms labor, and Data tabs should collapse into one monthly detail view, and the
drilldown should surface RevPAR index and guest scores now that they are loaded.

### The funnel principle (owner, 2026-07-15)

The dashboard starts high level, shows issues, then lets the user dig in to find
where the issue lives. Consequences: the daily pulse and monthly outlook are the
signal layer; CPOR and labor views are dig-in comparison tools reached after a
flag, always hotel side by side; the legacy Data tab is retired because the
drilldowns replaced it.

### Personas, not just cadences (owner, 2026-07-15 evening)

Different users enter the funnel at different heights. The CEO wants the highest
level: what is wrong that deserves attention, nothing more. The owner works at
the daily and diagnostic levels. Others (revenue manager, accounting) have their
own specifics. Implications, without over-engineering user accounts yet:

- The landing view should be an exception-first summary that works for the CEO
  reading it in ten seconds, with everything else one click deeper.
- Saved or role-default views are a future concept; a URL-state bookmark per
  person (already supported) is the stage-one version.
- Do not design one screen that tries to serve everyone at once.

### CPOR grouping confirmed; P&L structure is the mapping source

The owner specifically praised selecting collections (Rooms, Food and Beverage)
and then drilling to specific items. The department grouping the workshop called
"when a reliable mapping is available" is now sourced: the owner's P&Ls and GLs
(Dropbox, copies being provided) show how accounts roll up into departments and
how the owner is used to reading them. Build the item-tag-to-department mapping
from those statements rather than guessing from ProfitSword descriptions.


## Owner direction 2026-07-16 (density and STR)

- North star: a dashboard should be reviewable with as little scrolling as
  possible. Very large tables may scroll, but inside their own panel, never by
  scrolling the page away from the filters.
- Filters and parameters must stay visible while reviewing numbers. Implemented
  as a sticky command bar (tabs plus global filters) and sticky table headers.
- Size budget: design for the laptop first (roughly 1366x768); larger monitors
  simply get more table rows.
- STR tab: keep the Wright.BI look, borrow the revenue manager's structure
  (cards, sortable property table, comp set expansion, parity chart, trends).
- STAR familiarity: keep the hotel drill-down Analysis view as the default and
  offer a separate weekly STAR report presentation with familiar metric blocks
  and issue-colored change cells.
- Trend color should reveal performance against each hotel's own trajectory,
  not only whether an index is above or below 100. The drill-down trend line
  should carry compact values at readable intervals.
- STR period controls should follow cadence: 8/13/26/52 weeks,
  6/12/24/36 months, and one fixed YTD result for the selected year. Sort order
  must be reversible, and hotel summary KPIs must follow an explicit selected
  period rather than always showing the newest data.
