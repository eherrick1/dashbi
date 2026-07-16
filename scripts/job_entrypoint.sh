#!/bin/sh
# Cloud Run Job entrypoint.
#
# 1. Hydrate the local database from the current published GCS artifact so the
#    refresh builds on existing history instead of an empty database.
# 2. Run the dated refresh (source pulls + republish).
#
# `refresh` exits non-zero when any step fails, and `set -e` propagates that so
# the Job execution is marked failed and Cloud Scheduler can alert/retry.
#
# REFRESH_STEPS (space separated) overrides which feeds run. STR is excluded by
# default until the star files land in GCS; add "str" once that drop exists.
set -eu

STEPS="${REFRESH_STEPS:-financials gss daily pace publish}"

echo "[job] hydrating local database from GCS"
python -m wrightbi.cli hydrate-database

echo "[job] running refresh: steps = ${STEPS}"
# Word-splitting on ${STEPS} is intentional so each feed is a separate argv item.
# shellcheck disable=SC2086
python -m wrightbi.cli refresh --steps ${STEPS}

echo "[job] refresh complete"
