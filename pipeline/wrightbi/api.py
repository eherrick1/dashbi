"""Flask read API over the Wright.BI query layer."""
import datetime
import hmac
import os

from flask import Flask, jsonify, render_template, request

from . import hosting, query


def _integer_arg(name, required=False, minimum=None, maximum=None):
    raw = request.args.get(name)
    if raw is None:
        if required:
            raise ValueError(f"Missing required query parameter: {name}")
        return None
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"Query parameter {name} must be an integer") from exc
    if minimum is not None and value < minimum:
        raise ValueError(f"Query parameter {name} must be at least {minimum}")
    if maximum is not None and value > maximum:
        raise ValueError(f"Query parameter {name} must be at most {maximum}")
    return value


def _date_arg(name, required=False):
    raw = request.args.get(name)
    if raw is None:
        if required:
            raise ValueError(f"Missing required query parameter: {name}")
        return None
    try:
        return datetime.date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"Query parameter {name} must be an ISO date") from exc


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        ADMIN_TOKEN=os.environ.get("ADMIN_TOKEN", ""),
        MOCKUPS_ENABLED=os.environ.get("WRIGHTBI_MOCKUPS", "") == "1",
    )
    if test_config:
        app.config.update(test_config)

    @app.before_request
    def refresh_database_artifact():
        hosting.refresh_hosted_database()

    @app.before_request
    def require_api_token():
        expected = app.config.get("ADMIN_TOKEN", "")
        if not expected or not request.path.startswith("/api/"):
            return None
        supplied = request.headers.get("Authorization", "")
        prefix = "Bearer "
        if not supplied.startswith(prefix) or not hmac.compare_digest(
            supplied[len(prefix):], expected
        ):
            return jsonify({
                "error": {
                    "code": "unauthorized",
                    "message": "A valid bearer token is required.",
                }
            }), 401
        return None

    @app.errorhandler(ValueError)
    def invalid_request(error):
        return jsonify({
            "error": {"code": "invalid_request", "message": str(error)}
        }), 400

    @app.get("/readyz")
    @app.get("/healthz")
    def healthz():
        try:
            healthy = query.health()
        except Exception:
            healthy = False
        payload = {"status": "ok" if healthy else "unavailable"}
        artifact = hosting.hosted_artifact_status()
        if artifact["mode"] == "gcs":
            payload["artifact"] = artifact
        return jsonify(payload), (
            200 if healthy else 503
        )

    @app.get("/")
    def dashboard():
        return render_template(
            "dashboard.html",
            auth_enabled=bool(app.config.get("ADMIN_TOKEN")),
        )

    @app.get("/favicon.ico")
    def favicon():
        return "", 204

    @app.get("/mockups")
    def dashboard_mockups():
        if not app.config.get("MOCKUPS_ENABLED"):
            return jsonify({"error": {"code": "not_found",
                                      "message": "Mockups are disabled."}}), 404
        initial_view = request.args.get("view", "outlook")
        if initial_view not in {"outlook", "risk", "cpor"}:
            initial_view = "outlook"
        return render_template("dashboard_mockups.html", initial_view=initial_view)

    @app.get("/api/v1/hotels")
    def hotel_list():
        rows = query.hotels()
        return jsonify({"data": rows, "meta": {"count": len(rows)}})

    @app.get("/api/v1/periods")
    def period_list():
        rows = query.periods()
        return jsonify({"data": rows, "meta": {"count": len(rows)}})

    @app.get("/api/v1/scorecard")
    def scorecard():
        year = _integer_arg("year", required=True, minimum=2000, maximum=2100)
        month = _integer_arg("month", required=True, minimum=1, maximum=12)
        hotel_id = _integer_arg("hotel_id", minimum=1)
        rows = query.scorecard(year, month, hotel_id)
        return jsonify({
            "data": rows,
            "meta": {
                "count": len(rows),
                "year": year,
                "month": month,
                "hotel_id": hotel_id,
            },
        })

    @app.get("/api/v1/scorecard/history")
    def scorecard_history():
        year = _integer_arg("year", required=True, minimum=2000, maximum=2100)
        hotel_id = _integer_arg("hotel_id", minimum=1)
        rows = query.scorecard_history(year, hotel_id)
        return jsonify({
            "data": rows,
            "meta": {
                "count": len(rows),
                "year": year,
                "hotel_id": hotel_id,
            },
        })

    @app.get("/api/v1/daily")
    def daily_pulse():
        start = _date_arg("start", required=True)
        end = _date_arg("end", required=True)
        if start > end:
            raise ValueError("Query parameter start must not be after end")
        if (datetime.date.fromisoformat(end) -
                datetime.date.fromisoformat(start)).days > 30:
            raise ValueError("Daily query windows cannot exceed 31 days")
        hotel_id = _integer_arg("hotel_id", minimum=1)
        rows = query.daily_pulse(start, end, hotel_id)
        return jsonify({
            "data": rows,
            "meta": {
                "count": len(rows), "start": start, "end": end,
                "hotel_id": hotel_id,
                "occupancy_unit": "ratio",
                "currency": "USD",
                "variance_semantics": "actual_minus_comparison",
                "forecast_baseline": "prior_day_snapshot",
            },
        })

    @app.get("/api/v1/outlook")
    def outlook():
        year = _integer_arg("year", required=True, minimum=2000, maximum=2100)
        start_month = _integer_arg("start_month", required=True, minimum=1, maximum=12)
        end_month = _integer_arg("end_month", required=True, minimum=1, maximum=12)
        if end_month < start_month:
            raise ValueError("end_month must be on or after start_month")
        hotel_id = _integer_arg("hotel_id", minimum=1)
        as_of_text = _date_arg("as_of") or datetime.date.today().isoformat()
        as_of = datetime.date.fromisoformat(as_of_text)
        rows = query.outlook(year, start_month, end_month, hotel_id, as_of)
        return jsonify({
            "data": rows,
            "meta": {
                "count": len(rows),
                "year": year,
                "start_month": start_month,
                "end_month": end_month,
                "hotel_id": hotel_id,
                "as_of": as_of_text,
                "forecast_policy": {
                    "refresh_weekday": "Thursday",
                    "required_months": 3,
                    "confirmation_needed_after_days": 14,
                    "timestamp_semantics": "last_change_detected",
                },
            },
        })

    @app.get("/api/v1/hotel-workspace")
    def hotel_workspace():
        hotel_id = _integer_arg("hotel_id", required=True, minimum=1)
        year = _integer_arg("year", required=True, minimum=2000, maximum=2100)
        start_month = _integer_arg(
            "start_month", required=True, minimum=1, maximum=12
        )
        end_month = _integer_arg(
            "end_month", required=True, minimum=1, maximum=12
        )
        if end_month < start_month:
            raise ValueError("end_month must be on or after start_month")
        as_of_text = _date_arg("as_of") or datetime.date.today().isoformat()
        result = query.hotel_workspace(
            hotel_id, year, start_month, end_month,
            datetime.date.fromisoformat(as_of_text),
        )
        return jsonify({
            "data": result,
            "meta": {
                "hotel_id": hotel_id, "year": year,
                "start_month": start_month, "end_month": end_month,
                "as_of": as_of_text,
                "line_item_identity": "item_tag",
                "range_completeness": "missing_months_return_null",
                "month_context": "full_year",
            },
        })

    @app.get("/api/v1/cpor/items")
    def cpor_item_list():
        year = _integer_arg("year", minimum=2000, maximum=2100)
        rows = query.cpor_items(year)
        return jsonify({
            "data": rows,
            "meta": {"count": len(rows), "year": year},
        })

    @app.get("/api/v1/cpor")
    def cpor():
        year = _integer_arg("year", required=True, minimum=2000, maximum=2100)
        start_month = _integer_arg("start_month", required=True, minimum=1, maximum=12)
        end_month = _integer_arg("end_month", required=True, minimum=1, maximum=12)
        if end_month < start_month:
            raise ValueError("end_month must be on or after start_month")
        hotel_id = _integer_arg("hotel_id", minimum=1)
        item_tags = []
        for value in request.args.getlist("item_tag"):
            item_tags.extend(tag for tag in value.split(",") if tag.strip())
        rows = query.cpor(year, start_month, end_month, item_tags, hotel_id)
        period_basis = {
            period["data_basis"] for period in query.periods()
            if period["year"] == year and start_month <= period["month"] <= end_month
        }
        data_basis = next(iter(period_basis)) if len(period_basis) == 1 else "mixed"
        return jsonify({
            "data": rows,
            "meta": {
                "count": len(rows), "year": year,
                "start_month": start_month, "end_month": end_month,
                "hotel_id": hotel_id,
                "item_tags": list(dict.fromkeys(tag.strip().upper() for tag in item_tags)),
                "data_basis": data_basis,
                "calculation": "sum_cost_divided_by_sum_occupied_rooms",
                "completeness": "all_selected_items_and_room_months_required",
            },
        })

    @app.get("/api/v1/str/source")
    def str_source_status():
        """What is sitting in the STR drop folder versus what is loaded."""
        from . import str_ingest
        try:
            scan = str_ingest.scan()
        except Exception as error:
            return jsonify({
                "error": {"code": "str_folder_unavailable", "message": str(error)}
            }), 503
        return jsonify({
            "data": scan,
            "meta": {
                "writable": hosting.hosted_artifact_status()["mode"] == "local",
                "expected_cadence": "weekly, Wednesday or Thursday morning",
            },
        })

    @app.post("/api/v1/str/refresh")
    def str_refresh():
        """Load any star reports in the drop folder that are not yet audited.

        Only available when the app serves a local database. In hosted mode the
        SQLite file is a read-only artifact downloaded from GCS, so a write here
        would be silently discarded on the next refresh.
        """
        from . import str_ingest
        if hosting.hosted_artifact_status()["mode"] != "local":
            return jsonify({"error": {
                "code": "read_only_artifact",
                "message": "This deployment serves a published database. Run the "
                           "scheduled refresh to load new star reports.",
            }}), 409
        try:
            summary = str_ingest.ingest_directory(only_new=True)
        except FileNotFoundError as error:
            return jsonify({
                "error": {"code": "str_folder_unavailable", "message": str(error)}
            }), 503
        summary["message"] = str_ingest.summary_text(summary)
        return jsonify({
            "data": summary,
            "meta": {"only_new": True, "source": "str_star_report"},
        })

    @app.get("/api/v1/market/periods")
    def market_period_list():
        rows = query.market_periods()
        return jsonify({
            "data": rows,
            "meta": {"count": len(rows), "grains": list(query.MARKET_GRAINS)},
        })

    @app.get("/api/v1/market")
    def market():
        grain = request.args.get("grain", "week")
        period_end = _date_arg("period_end", required=True)
        hotel_id = _integer_arg("hotel_id", minimum=1)
        rows = query.market(grain, period_end, hotel_id)
        return jsonify({
            "data": rows,
            "meta": {
                "count": len(rows), "grain": grain,
                "period_end": period_end, "hotel_id": hotel_id,
                "units": {
                    "occupancy": "percent_number",
                    "changes": "percent_number",
                    "indexes": "base_100_points",
                    "ranks": "n_of_m_text",
                },
                "source": "str_star_report",
            },
        })


    @app.get("/api/v1/market/trend")
    def market_trend():
        grain = request.args.get("grain", "week")
        periods = _integer_arg("periods", minimum=2, maximum=60) or 13
        hotel_id = _integer_arg("hotel_id", minimum=1)
        rows = query.market_trend(grain, hotel_id, periods)
        return jsonify({
            "data": rows,
            "meta": {
                "count": len(rows), "grain": grain,
                "periods": periods, "hotel_id": hotel_id,
            },
        })

    @app.get("/api/v1/market/hotel")
    def market_hotel():
        hotel_id = _integer_arg("hotel_id", required=True, minimum=1)
        grain = request.args.get("grain", "week")
        periods = _integer_arg("periods", minimum=2, maximum=60) or 13
        result = query.market_hotel(hotel_id, grain, periods)
        return jsonify({
            "data": result,
            "meta": {
                "hotel_id": hotel_id, "grain": grain, "periods": periods,
                "revenue_source": "fact_room_daily_summed_to_str_windows",
                "revenue_completeness": "check_days_with_data_vs_period_days",
            },
        })

    @app.get("/api/v1/pace/snapshots")
    def pace_snapshot_list():
        rows = query.pace_snapshots()
        return jsonify({"data": rows, "meta": {"count": len(rows)}})

    @app.get("/api/v1/pace")
    def pace():
        start = _date_arg("start", required=True)
        end = _date_arg("end", required=True)
        as_of = _date_arg("as_of", required=True)
        compare_as_of = _date_arg("compare_as_of", required=True)
        hotel_id = _integer_arg("hotel_id", minimum=1)
        if start > end:
            raise ValueError("Query parameter start must not be after end")
        if compare_as_of >= as_of:
            raise ValueError("compare_as_of must be earlier than as_of")
        rows = query.sales_pace(start, end, as_of, compare_as_of, hotel_id)
        return jsonify({
            "data": rows,
            "meta": {
                "count": len(rows), "start": start, "end": end,
                "as_of": as_of, "compare_as_of": compare_as_of,
                "hotel_id": hotel_id,
            },
        })

    return app


app = create_app()
