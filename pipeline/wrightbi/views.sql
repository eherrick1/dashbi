-- Wright.BI scorecard query layer.
--
-- These views use SQL constructs supported by SQLite and PostgreSQL. The layer is
-- intentionally staged so source aggregation, period comparison, metric math, and
-- presentation scoring can evolve independently.

DROP VIEW IF EXISTS vw_scorecard;
DROP VIEW IF EXISTS vw_scorecard_metrics;
DROP VIEW IF EXISTS vw_scorecard_periods;
DROP VIEW IF EXISTS vw_financial_monthly;
DROP VIEW IF EXISTS vw_guest_score_monthly;
DROP VIEW IF EXISTS vw_sales_pace_daily;
DROP VIEW IF EXISTS vw_reporting_periods;

-- One row per hotel and month. Scenario columns stay explicit because ProfitSword
-- sends actual, budget, and forecast as separate datasets.
CREATE VIEW vw_financial_monthly AS
SELECT
    f.hotel_id,
    h.name AS hotel_name,
    h.profitsword_site_tag AS site_tag,
    f.year,
    f.month,
    SUM(CASE WHEN LOWER(f.scenario) = 'actual' AND UPPER(f.item_tag) = 'TOTOPRV' THEN f.amt END) AS actual_revenue,
    SUM(CASE WHEN LOWER(f.scenario) = 'budget' AND UPPER(f.item_tag) = 'TOTOPRV' THEN f.amt END) AS budget_revenue,
    SUM(CASE WHEN LOWER(f.scenario) = 'forecast' AND UPPER(f.item_tag) = 'TOTOPRV' THEN f.amt END) AS forecast_revenue,
    SUM(CASE WHEN LOWER(f.scenario) = 'actual' AND UPPER(f.item_tag) = 'TOTGOP' THEN f.amt END) AS actual_gop,
    SUM(CASE WHEN LOWER(f.scenario) = 'budget' AND UPPER(f.item_tag) = 'TOTGOP' THEN f.amt END) AS budget_gop,
    SUM(CASE WHEN LOWER(f.scenario) = 'forecast' AND UPPER(f.item_tag) = 'TOTGOP' THEN f.amt END) AS forecast_gop,
    SUM(CASE WHEN LOWER(f.scenario) = 'actual' AND UPPER(f.item_tag) = 'TOTRMEX' THEN f.amt END) AS actual_rooms_expense,
    SUM(CASE WHEN LOWER(f.scenario) = 'budget' AND UPPER(f.item_tag) = 'TOTRMEX' THEN f.amt END) AS budget_rooms_expense,
    SUM(CASE WHEN LOWER(f.scenario) = 'forecast' AND UPPER(f.item_tag) = 'TOTRMEX' THEN f.amt END) AS forecast_rooms_expense,
    SUM(CASE WHEN LOWER(f.scenario) = 'actual' AND UPPER(f.item_tag) = 'TOTRMPY' THEN f.amt END) AS actual_rooms_labor,
    SUM(CASE WHEN LOWER(f.scenario) = 'budget' AND UPPER(f.item_tag) = 'TOTRMPY' THEN f.amt END) AS budget_rooms_labor,
    SUM(CASE WHEN LOWER(f.scenario) = 'forecast' AND UPPER(f.item_tag) = 'TOTRMPY' THEN f.amt END) AS forecast_rooms_labor,
    SUM(CASE WHEN LOWER(f.scenario) = 'actual' AND UPPER(f.item_tag) = 'RF0001' THEN f.stat END) AS actual_occupied_rooms,
    SUM(CASE WHEN LOWER(f.scenario) = 'budget' AND UPPER(f.item_tag) = 'RF0001' THEN f.stat END) AS budget_occupied_rooms,
    SUM(CASE WHEN LOWER(f.scenario) = 'forecast' AND UPPER(f.item_tag) = 'RF0001' THEN f.stat END) AS forecast_occupied_rooms,
    MAX(CASE WHEN LOWER(f.scenario) = 'actual' THEN 1 ELSE 0 END) AS has_actual,
    MAX(CASE WHEN LOWER(f.scenario) = 'budget' THEN 1 ELSE 0 END) AS has_budget,
    MAX(CASE WHEN LOWER(f.scenario) = 'forecast' THEN 1 ELSE 0 END) AS has_forecast
FROM fact_financial AS f
JOIN dim_hotel AS h ON h.hotel_id = f.hotel_id
WHERE UPPER(f.item_tag) IN ('RF0001', 'TOTOPRV', 'TOTGOP', 'TOTRMEX', 'TOTRMPY')
GROUP BY
    f.hotel_id,
    h.name,
    h.profitsword_site_tag,
    f.year,
    f.month;

-- One global accounting status per month. Unclassified periods stay open until
-- accounting explicitly certifies them.
CREATE VIEW vw_reporting_periods AS
SELECT
    p.year,
    p.month,
    COALESCE(s.status, 'open') AS period_status,
    CASE WHEN s.status = 'certified_actual' THEN 'actual' ELSE 'forecast' END AS data_basis,
    s.certified_at,
    s.note AS status_note
FROM (
    SELECT DISTINCT year, month FROM fact_financial
) AS p
LEFT JOIN reporting_period_status AS s
    ON s.year = p.year AND s.month = p.month;

-- Select one complete current-period scenario, then attach prior-year actuals.
CREATE VIEW vw_scorecard_periods AS
SELECT
    cur.*,
    rp.period_status,
    rp.data_basis,
    rp.certified_at,
    rp.status_note,
    CASE WHEN rp.data_basis = 'actual' THEN cur.actual_revenue
         ELSE cur.forecast_revenue END AS current_revenue,
    CASE WHEN rp.data_basis = 'actual' THEN cur.actual_gop
         ELSE cur.forecast_gop END AS current_gop,
    CASE WHEN rp.data_basis = 'actual' THEN cur.actual_rooms_expense
         ELSE cur.forecast_rooms_expense END AS current_rooms_expense,
    CASE WHEN rp.data_basis = 'actual' THEN cur.actual_rooms_labor
         ELSE cur.forecast_rooms_labor END AS current_rooms_labor,
    CASE WHEN rp.data_basis = 'actual' THEN cur.actual_occupied_rooms
         ELSE cur.forecast_occupied_rooms END AS current_occupied_rooms,
    ly.actual_revenue AS last_year_revenue,
    ly.actual_gop AS last_year_gop,
    ly.actual_rooms_expense AS last_year_rooms_expense,
    ly.actual_rooms_labor AS last_year_rooms_labor,
    ly.actual_occupied_rooms AS last_year_occupied_rooms,
    CASE WHEN ly.has_actual = 1 THEN 1 ELSE 0 END AS has_last_year
FROM vw_financial_monthly AS cur
JOIN vw_reporting_periods AS rp
    ON rp.year = cur.year AND rp.month = cur.month
LEFT JOIN vw_financial_monthly AS ly
    ON ly.hotel_id = cur.hotel_id
   AND ly.year = cur.year - 1
   AND ly.month = cur.month;

-- Consolidated guest metrics already normalized by ProfitSword across brands.
CREATE VIEW vw_guest_score_monthly AS
SELECT
    hotel_id,
    year,
    month,
    AVG(CASE WHEN description = 'Primary Metric - Intent to Recommend (Property)'
        THEN score END) AS intent_to_recommend_score,
    AVG(CASE WHEN description = 'Primary Metric - Intent to Recommend (Property)'
        THEN benchmark_score END) AS intent_to_recommend_benchmark,
    AVG(CASE WHEN description = 'Stay Score'
        THEN score END) AS stay_score,
    AVG(CASE WHEN description = 'Stay Score'
        THEN benchmark_score END) AS stay_score_benchmark
FROM fact_guest_score
GROUP BY hotel_id, year, month;

-- Privacy-minimized sales pace at the comparison grain used by the UI.
CREATE VIEW vw_sales_pace_daily AS
SELECT
    p.hotel_id,
    h.name AS hotel_name,
    p.site_tag,
    p.as_of_date,
    p.stay_date,
    SUM(CASE WHEN LOWER(p.booking_status) IN ('definite', 'tentative')
        THEN p.room_nights ELSE 0 END) AS room_nights,
    SUM(CASE WHEN LOWER(p.booking_status) IN ('definite', 'tentative')
        THEN p.room_revenue ELSE 0 END) AS room_revenue,
    SUM(CASE WHEN LOWER(p.booking_status) = 'definite'
        THEN p.room_nights ELSE 0 END) AS definite_room_nights,
    SUM(CASE WHEN LOWER(p.booking_status) = 'definite'
        THEN p.room_revenue ELSE 0 END) AS definite_room_revenue,
    SUM(CASE WHEN LOWER(p.booking_status) = 'tentative'
        THEN p.room_nights ELSE 0 END) AS tentative_room_nights,
    SUM(CASE WHEN LOWER(p.booking_status) = 'tentative'
        THEN p.room_revenue ELSE 0 END) AS tentative_room_revenue,
    SUM(p.source_record_count) AS source_record_count
FROM fact_sales_pace AS p
JOIN dim_hotel AS h ON h.hotel_id = p.hotel_id
GROUP BY p.hotel_id, h.name, p.site_tag, p.as_of_date, p.stay_date;

-- Translate the core DAX measures. NULLIF prevents division errors. COALESCE to
-- zero matches DAX DIVIDE(..., 0); measures whose DAX fallback is BLANK stay NULL.
CREATE VIEW vw_scorecard_metrics AS
WITH unit_metrics AS (
    SELECT
        p.*,
        COALESCE(1.0 * p.actual_gop / NULLIF(p.actual_revenue, 0), 0) AS actual_gop_margin,
        COALESCE(1.0 * p.current_gop / NULLIF(p.current_revenue, 0), 0) AS current_gop_margin,
        COALESCE(1.0 * p.budget_gop / NULLIF(p.budget_revenue, 0), 0) AS budget_gop_margin,
        COALESCE(1.0 * p.last_year_gop / NULLIF(p.last_year_revenue, 0), 0) AS last_year_gop_margin,
        COALESCE(1.0 * p.actual_rooms_expense / NULLIF(p.actual_occupied_rooms, 0), 0) AS actual_rooms_cpor,
        COALESCE(1.0 * p.current_rooms_expense / NULLIF(p.current_occupied_rooms, 0), 0) AS current_rooms_cpor,
        COALESCE(1.0 * p.budget_rooms_expense / NULLIF(p.budget_occupied_rooms, 0), 0) AS budget_rooms_cpor,
        COALESCE(1.0 * p.last_year_rooms_expense / NULLIF(p.last_year_occupied_rooms, 0), 0) AS last_year_rooms_cpor,
        COALESCE(1.0 * p.actual_rooms_labor / NULLIF(p.actual_occupied_rooms, 0), 0) AS actual_rooms_labor_cpor,
        COALESCE(1.0 * p.current_rooms_labor / NULLIF(p.current_occupied_rooms, 0), 0) AS current_rooms_labor_cpor,
        COALESCE(1.0 * p.budget_rooms_labor / NULLIF(p.budget_occupied_rooms, 0), 0) AS budget_rooms_labor_cpor,
        COALESCE(1.0 * p.last_year_rooms_labor / NULLIF(p.last_year_occupied_rooms, 0), 0) AS last_year_rooms_labor_cpor
    FROM vw_scorecard_periods AS p
)
SELECT
    u.*,
    u.current_revenue - u.budget_revenue AS revenue_variance,
    u.current_gop - u.budget_gop AS gop_variance,
    COALESCE(1.0 * u.current_revenue / NULLIF(u.budget_revenue, 0), 0) AS revenue_vs_budget_index,
    COALESCE(1.0 * u.current_revenue / NULLIF(u.last_year_revenue, 0), 0) AS revenue_vs_last_year_index,
    COALESCE(1.0 * u.current_gop_margin / NULLIF(u.budget_gop_margin, 0), 0) AS gop_margin_vs_budget_index,
    COALESCE(1.0 * u.current_gop_margin / NULLIF(u.last_year_gop_margin, 0), 0) AS gop_margin_vs_last_year_index,
    COALESCE(1.0 * (u.current_gop - u.budget_gop) /
        NULLIF(u.current_revenue - u.budget_revenue, 0), 0) AS flow_through,
    CASE
        WHEN ABS(u.current_revenue - u.budget_revenue) < 100 THEN NULL
        WHEN u.current_revenue - u.budget_revenue > 0 THEN
            1.0 * (u.current_gop - u.budget_gop) /
                NULLIF(u.current_revenue - u.budget_revenue, 0)
        WHEN u.current_revenue - u.budget_revenue < 0 THEN
            1 - (1.0 * (u.current_gop - u.budget_gop) /
                NULLIF(u.current_revenue - u.budget_revenue, 0))
    END AS gop_efficiency,
    CASE
        WHEN ABS(u.current_revenue - u.budget_revenue) < 100
            THEN CASE WHEN u.current_gop - u.budget_gop >= 0 THEN 'YES' ELSE 'NO' END
        WHEN u.current_revenue - u.budget_revenue > 0
            THEN CASE WHEN 1.0 * (u.current_gop - u.budget_gop) /
                NULLIF(u.current_revenue - u.budget_revenue, 0) >= 0.50 THEN 'YES' ELSE 'NO' END
        WHEN u.current_revenue - u.budget_revenue < 0
            THEN CASE WHEN 1.0 * (u.current_gop - u.budget_gop) /
                NULLIF(u.current_revenue - u.budget_revenue, 0) <= 0.50 THEN 'YES' ELSE 'NO' END
        ELSE 'NO'
    END AS flow_through_achieved,
    COALESCE(1.0 * u.budget_rooms_cpor / NULLIF(u.current_rooms_cpor, 0), 0) AS rooms_cpor_vs_budget_index,
    COALESCE(1.0 * u.last_year_rooms_cpor / NULLIF(u.current_rooms_cpor, 0), 0) AS rooms_cpor_vs_last_year_index,
    u.budget_rooms_cpor - u.current_rooms_cpor AS rooms_cpor_vs_budget_amount,
    u.last_year_rooms_cpor - u.current_rooms_cpor AS rooms_cpor_vs_last_year_amount,
    CASE WHEN u.budget_rooms_labor_cpor = 0 THEN NULL
        ELSE 1.0 * u.budget_rooms_labor_cpor / NULLIF(u.current_rooms_labor_cpor, 0)
    END AS rooms_labor_cpor_vs_budget_index,
    CASE WHEN u.last_year_rooms_labor_cpor = 0 THEN NULL
        ELSE 1.0 * u.last_year_rooms_labor_cpor / NULLIF(u.current_rooms_labor_cpor, 0)
    END AS rooms_labor_cpor_vs_last_year_index,
    u.budget_rooms_labor_cpor - u.current_rooms_labor_cpor AS rooms_labor_cpor_vs_budget_amount,
    u.last_year_rooms_labor_cpor - u.current_rooms_labor_cpor AS rooms_labor_cpor_vs_last_year_amount
FROM unit_metrics AS u;

-- Stable presentation contract for the API and UI. STR RevPAR index joins from
-- fact_market at month grain. Missing inputs contribute zero, so overall_score
-- remains on a 0 to 11 scale while financial_score exposes the 0 to 7 subtotal.
CREATE VIEW vw_scorecard AS
SELECT
    m.*,
    mk.revpar_index,
    mk.revpar_index_change_pct AS revpar_index_change,
    g.intent_to_recommend_score,
    g.intent_to_recommend_benchmark,
    g.stay_score,
    g.stay_score_benchmark,
    CASE WHEN m.revenue_vs_budget_index >= 1 THEN 1 ELSE 0 END AS score_revenue_vs_budget,
    CASE WHEN m.revenue_vs_last_year_index >= 1 THEN 1 ELSE 0 END AS score_revenue_vs_last_year,
    CASE WHEN m.gop_margin_vs_budget_index >= 1 THEN 1 ELSE 0 END AS score_gop_vs_budget,
    CASE WHEN m.gop_margin_vs_last_year_index >= 1 THEN 1 ELSE 0 END AS score_gop_vs_last_year,
    -- The 0.001 thresholds below intentionally preserve the legacy DAX definition.
    CASE WHEN m.rooms_labor_cpor_vs_budget_index >= 0.001 THEN 1 ELSE 0 END AS score_labor_vs_budget,
    CASE WHEN m.rooms_labor_cpor_vs_last_year_index >= 0.001 THEN 1 ELSE 0 END AS score_labor_vs_last_year,
    CASE WHEN m.gop_efficiency >= 0.5 THEN 1 ELSE 0 END AS score_gop_efficiency,
    -- Legacy DAX: INT([Avg RevPAR Index]>=1) and INT([Avg RevPAR Index Chg]>=.001)
    -- expressed in the source's base-100 index points and percent-change units.
    CASE WHEN mk.revpar_index >= 100 THEN 1 ELSE 0 END AS score_revpar_index,
    CASE WHEN mk.revpar_index_change_pct >= 0.001 THEN 1 ELSE 0 END AS score_revpar_change,
    CASE WHEN g.intent_to_recommend_score >= 70 THEN 1 ELSE 0 END AS score_intent_to_recommend,
    CASE WHEN g.stay_score >= 80 THEN 1 ELSE 0 END AS score_stay,
    (
        CASE WHEN m.revenue_vs_budget_index >= 1 THEN 1 ELSE 0 END +
        CASE WHEN m.revenue_vs_last_year_index >= 1 THEN 1 ELSE 0 END +
        CASE WHEN m.gop_margin_vs_budget_index >= 1 THEN 1 ELSE 0 END +
        CASE WHEN m.gop_margin_vs_last_year_index >= 1 THEN 1 ELSE 0 END +
        CASE WHEN m.rooms_labor_cpor_vs_budget_index >= 0.001 THEN 1 ELSE 0 END +
        CASE WHEN m.rooms_labor_cpor_vs_last_year_index >= 0.001 THEN 1 ELSE 0 END +
        CASE WHEN m.gop_efficiency >= 0.5 THEN 1 ELSE 0 END
    ) AS financial_score,
    (
        CASE WHEN m.revenue_vs_budget_index >= 1 THEN 1 ELSE 0 END +
        CASE WHEN m.revenue_vs_last_year_index >= 1 THEN 1 ELSE 0 END +
        CASE WHEN m.gop_margin_vs_budget_index >= 1 THEN 1 ELSE 0 END +
        CASE WHEN m.gop_margin_vs_last_year_index >= 1 THEN 1 ELSE 0 END +
        CASE WHEN m.rooms_labor_cpor_vs_budget_index >= 0.001 THEN 1 ELSE 0 END +
        CASE WHEN m.rooms_labor_cpor_vs_last_year_index >= 0.001 THEN 1 ELSE 0 END +
        CASE WHEN m.gop_efficiency >= 0.5 THEN 1 ELSE 0 END +
        CASE WHEN mk.revpar_index >= 100 THEN 1 ELSE 0 END +
        CASE WHEN mk.revpar_index_change_pct >= 0.001 THEN 1 ELSE 0 END +
        CASE WHEN g.intent_to_recommend_score >= 70 THEN 1 ELSE 0 END +
        CASE WHEN g.stay_score >= 80 THEN 1 ELSE 0 END
    ) AS overall_score,
    7 AS financial_score_possible,
    11 AS overall_score_possible
FROM vw_scorecard_metrics AS m
LEFT JOIN vw_guest_score_monthly AS g
    ON g.hotel_id = m.hotel_id
   AND g.year = m.year
   AND g.month = m.month
LEFT JOIN fact_market AS mk
    ON mk.hotel_id = m.hotel_id
   AND mk.grain = 'month'
   AND mk.year = m.year
   AND mk.month = m.month;
