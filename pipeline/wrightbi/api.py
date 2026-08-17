"""Flask read API over the Wright.BI query layer."""
import datetime
import hmac
import os

from flask import Flask, jsonify, render_template, request

from . import auth, config, hosting, query, storage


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


def _asset_version(app):
    """Newest mtime across static files, so browsers refetch CSS/JS after a
    deploy instead of serving a stale cached copy."""
    newest = 0
    static_folder = app.static_folder or ""
    for name in os.listdir(static_folder) if os.path.isdir(static_folder) else []:
        path = os.path.join(static_folder, name)
        if os.path.isfile(path):
            newest = max(newest, int(os.path.getmtime(path)))
    return str(newest)


def _publish_after_ingest(summary):
    """Push the local database to GCS after a successful ingest.

    Returns None when nothing was loaded or no bucket is configured. A publish
    failure is reported, not raised: the star report is already safely in the
    local store, and losing that result to a network error would be worse than
    a stale hosted copy.
    """
    if not summary.get("loaded"):
        return None
    cfg = config.load().get("hosting", {}) or {}
    bucket = os.environ.get("WRIGHTBI_GCS_BUCKET") or cfg.get("gcs_bucket")
    if not bucket:
        return {"status": "skipped", "reason": "no_bucket",
                "note": "No GCS bucket is configured, so nothing was published."}
    object_name = (os.environ.get("WRIGHTBI_GCS_OBJECT")
                   or cfg.get("gcs_object") or "artifacts/wrightbi.db")
    coverage = query.latest_night_coverage()
    note = ""
    if coverage["date"] and not coverage["complete"]:
        note = (f"Note: {coverage['date']} has actuals for "
                f"{coverage['posted']} of {coverage['active']} hotels, so the "
                "published copy carries that gap too.")
    try:
        result = hosting.publish_database(bucket, object_name)
    except Exception as error:
        return {
            "status": "failed", "bucket": bucket, "object": object_name,
            "error": f"{type(error).__name__}: {error}",
            "note": "The star report loaded locally, but publishing failed: "
                    f"{type(error).__name__}. The hosted copy is unchanged.",
        }
    storage.log_pull("hosting", f"gs://{bucket}/{object_name}", {
        "generation": result["generation"], "status": "published",
        "trigger": "str_check_for_updates",
    }, result["size"])
    return {
        "status": "published", "coverage": coverage,
        "note": ("Published to the hosted copy. " + note) if note
                else "Published to the hosted copy.",
        **result,
    }


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        ADMIN_TOKEN=os.environ.get("ADMIN_TOKEN", ""),
        # Hashed, expiring guest tokens. Published as a Secret Manager-backed
        # env var so revoking one viewer never disturbs the owner token.
        GUEST_TOKENS=os.environ.get(auth.ENV_VAR, ""),
        MOCKUPS_ENABLED=os.environ.get("WRIGHTBI_MOCKUPS", "") == "1",
    )
    if test_config:
        app.config.update(test_config)

    # Parse the guest list once, at startup. A malformed list stops this
    # revision from booting instead of quietly serving with no guest access,
    # and Cloud Run keeps the previous healthy revision in that case.
    app.config["GUEST_TOKEN_ENTRIES"] = auth.parse(app.config.get("GUEST_TOKENS", ""))

    asset_version = _asset_version(app)

    @app.url_defaults
    def _versioned_static(endpoint, values):
        if endpoint == "static":
            values.setdefault("v", asset_version)

    @app.before_request
    def refresh_database_artifact():
        hosting.refresh_hosted_database()

    @app.before_request
    def require_api_token():
        expected = app.config.get("ADMIN_TOKEN", "")
        guests = app.config.get("GUEST_TOKEN_ENTRIES", [])
        # Either credential turns auth on. Keying this off ADMIN_TOKEN alone
        # would serve a guest-token-only deployment wide open, silently
        # ignoring the very list it was told to enforce.
        if not (expected or guests) or not request.path.startswith("/api/"):
            return None
        header = request.headers.get("Authorization", "")
        prefix = "Bearer "
        supplied = header[len(prefix):] if header.startswith(prefix) else ""
        if expected and supplied and hmac.compare_digest(supplied, expected):
            return None
        record, status = auth.check(supplied, guests)
        if status == "valid":
            return None
        if status == "expired":
            # Tell a real guest why their link stopped working. Only the holder
            # of a genuine token can see this, so it reveals nothing useful.
            return jsonify({"error": {
                "code": "access_expired",
                "message": (
                    f"This access link expired on {record['expires']}. "
                    "Ask Eddie for a new one."
                ),
            }}), 401
        return jsonify({
            "error": {
                "code": "unauthorized",
                "message": "A valid bearer token is required.",
            }
        }), 401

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
        # Ingest actions only exist against a local store. When this process
        # serves the published GCS artifact the database is read-only, so the
        # UI says which one it is instead of offering buttons that cannot work.
        return render_template(
            "dashboard.html",
            auth_enabled=bool(app.config.get("ADMIN_TOKEN")
                              or app.config.get("GUEST_TOKEN_ENTRIES")),
            local_database=hosting.hosted_artifact_status()["mode"] == "local",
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
        hotel_id = _integer_arg("hotel_id", minimum=1)
        start_month = _integer_arg("start_month", minimum=1, maximum=12)
        end_month = _integer_arg("end_month", minimum=1, maximum=12)
        if start_month is not None or end_month is not None:
            # Range mode (quarter / YTD / any span): aggregated + re-scored.
            if start_month is None or end_month is None:
                raise ValueError("start_month and end_month are required together")
            if end_month < start_month:
                raise ValueError("end_month must be on or after start_month")
            rows = query.scorecard_range(year, start_month, end_month, hotel_id)
            meta = {"year": year, "start_month": start_month, "end_month": end_month}
        else:
            month = _integer_arg("month", required=True, minimum=1, maximum=12)
            rows = query.scorecard(year, month, hotel_id)
            meta = {"year": year, "month": month}
        return jsonify({
            "data": rows,
            "meta": {"count": len(rows), "hotel_id": hotel_id, **meta},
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

    @app.get("/api/v1/daily/latest")
    def daily_latest():
        hotel_id = _integer_arg("hotel_id", minimum=1)
        latest = query.latest_daily_date(hotel_id)
        return jsonify({
            "data": {"latest_date": latest},
            "meta": {"hotel_id": hotel_id},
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
        # New market rows are useless to the published copy until they ship, so
        # loading and publishing are one action. The coverage note rides along
        # because publish pushes the whole database, including any daily gap a
        # half-finished refresh left behind.
        summary["publish"] = _publish_after_ingest(summary)
        if summary["publish"] and summary["publish"].get("note"):
            summary["message"] += " " + summary["publish"]["note"]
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
