// A shared link carries its token as ?t=. Claim it before anything reads
// state.token, save it like a typed one, and strip it from the address bar so
// the secret does not stay in the visible URL, bookmarks, or a copied link.
(function claimLinkToken() {
  const params = new URLSearchParams(window.location.search);
  const supplied = (params.get("t") || "").trim();
  if (!supplied) return;
  localStorage.setItem("wrightbiToken", supplied);
  sessionStorage.removeItem("wrightbiToken");
  params.delete("t");
  const query = params.toString();
  window.history.replaceState(
    {}, "", window.location.pathname + (query ? `?${query}` : "") + window.location.hash
  );
})();

const state = {
  periods: [], hotels: [], rows: [], history: [], view: "daily", lastDeepView: "cpor",
  scMode: "month", scYear: null, scMonth: null, scQuarter: null,
  token: localStorage.getItem("wrightbiToken") || sessionStorage.getItem("wrightbiToken") || "",
  scSummaryCollapsed: localStorage.getItem("wrightbiScSummary") !== "open",
  loadVersion: 0, paceSnapshots: [], paceRows: [],
  outlookRows: [], outlookHorizon: "rest", outlookMode: localStorage.getItem("wrightbiOutlookMode") || "percent", outlookStartMonth: null,
  outlookYear: null, detailRows: [], detailHotelId: null, detailMonth: null,
  detailLineItems: [], detailFromMonth: null, detailThroughMonth: null,
  detailWorkspaceLoadVersion: 0,
  dailyRows: [], dailyDays: 1, dailyEnd: null, dailyLoadVersion: 0, dailyError: null,
  dailyDrillRows: [], dailyDrillHotelId: null, dailyDrillOrder: [],
  dailyDrillYear: null, dailyDrillMonth: null,
  cporItems: [], cporCatalogYear: null, cporSelected: [], cporRows: [],
  cporShowAll: false, cporYear: null, cporStartMonth: null, cporEndMonth: null,
  cporLoadVersion: 0,
  strPeriods: [], strRows: [], strTrend: [], strGrain: "week",
  strPeriodEnd: null, strSort: "revpar_index_change_pct", strSortDirection: "desc",
  strLoadVersion: 0,
  strView: "snapshot", strWindow: 13, strWindowByGrain: {week: 13, month: 12}, strMatrixMetric: "revpar_index",
  strHotel: {id: null, name: "", view: "analysis", grain: "week", window: 13, windowByGrain: {week: 13, month: 12}, metric: "revpar_index", periodEnd: null, starPeriodEnd: null, data: null, loadVersion: 0},
};

const el = (id) => document.getElementById(id);
const monthName = (month) => new Intl.DateTimeFormat("en", {month: "short"}).format(new Date(2020, month - 1, 1));
const number = (value, digits = 0) => value == null ? "--" : Number(value).toLocaleString("en-US", {maximumFractionDigits: digits, minimumFractionDigits: digits});
const currency = (value) => value == null ? "--" : Number(value).toLocaleString("en-US", {style: "currency", currency: "USD", maximumFractionDigits: 0});
const percent = (value) => value == null ? "--" : Number(value).toLocaleString("en-US", {style: "percent", maximumFractionDigits: 1});
const money2 = (value) => value == null ? "--" : Number(value).toLocaleString("en-US", {style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2});
const signedNumber = (value) => value == null ? "--" : `${Number(value) > 0 ? "+" : ""}${number(value)}`;
const signedCurrency = (value) => value == null ? "--" : `${Number(value) > 0 ? "+" : ""}${currency(value)}`;
const signedMoney2 = (value) => value == null ? "--" : `${Number(value) > 0 ? "+" : ""}${money2(value)}`;
const signedPercent = (value) => value == null ? "--" : `${Number(value) > 0 ? "+" : ""}${percent(value)}`;
const signedSourcePercent = (value) => value == null ? "--" : `${Number(value) > 0 ? "+" : ""}${number(value, 1)}%`;
const signedPoints = (value) => value == null ? "--" : `${Number(value) > 0 ? "+" : ""}${number(Number(value) * 100, 1)} pts`;
const localIsoDate = (date) => {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
};
const parseIsoDate = (value) => new Date(`${value}T00:00:00`);
const shiftIsoDate = (value, days) => {
  const date = parseIsoDate(value);
  date.setDate(date.getDate() + days);
  return localIsoDate(date);
};
const longDate = (value) => new Intl.DateTimeFormat("en", {
  weekday: "long", month: "long", day: "numeric", year: "numeric",
}).format(parseIsoDate(value));
const outlookVarianceText = (label, budget, variancePercent, varianceDollars) => {
  if (state.outlookMode === "dollars") {
    // Actual (or forecast) dollars = budget + variance-to-budget.
    const actual = Number(budget) + Number(varianceDollars);
    return `${label} ${Number.isFinite(actual) ? currency(actual) : "--"}`;
  }
  const canPercent = Number(budget) > 0 && variancePercent != null;
  return `${label} ${canPercent ? signedPercent(variancePercent) : signedCurrency(varianceDollars)}`;
};
const average = (rows, key) => {
  const values = rows.map((row) => Number(row[key])).filter(Number.isFinite);
  return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
};

async function api(path, options = {}) {
  const headers = state.token ? {Authorization: `Bearer ${state.token}`} : {};
  const response = await fetch(path, {...options, headers});
  if (response.status === 401) {
    // An expired share link explains itself in the dialog. Without that, a
    // guest just sees a password box for a password they were never given.
    const denied = await response.json().catch(() => null);
    const note = el("authNote");
    if (note && denied?.error?.code === "access_expired") {
      note.textContent = denied.error.message;
    }
    el("authDialog").showModal();
    throw new Error(denied?.error?.message || "API authorization is required.");
  }
  if (!response.ok) {
    // Ingest endpoints explain themselves; surface their message, not a code.
    const detail = await response.json().catch(() => null);
    throw new Error(detail?.error?.message
      || `Request failed with status ${response.status}.`);
  }
  return response.json();
}

function setBusy(message) {
  el("basisPill").textContent = "Loading";
  el("basisText").textContent = message;
  el("tableBody").replaceChildren();
  el("emptyState").hidden = false;
  el("emptyState").textContent = message;
}

// Resolve the selected scorecard span {year, start, end}. Month mode is a single
// month; quarter/YTD widen it. `month` is the anchor (most recent) month, used for
// the basis banner and hotel drill-downs.
function scRange() {
  const year = state.scYear;
  if (state.scMode === "quarter") {
    const start = (state.scQuarter - 1) * 3 + 1;
    return {year, start, end: start + 2, month: start + 2};
  }
  if (state.scMode === "ytd") {
    return {year, start: 1, end: state.scMonth, month: state.scMonth};
  }
  return {year, start: state.scMonth, end: state.scMonth, month: state.scMonth};
}

function rangeBasis(year, start, end) {
  const months = state.periods.filter((p) => p.year === year && p.month >= start && p.month <= end);
  if (!months.length) return "forecast";
  const bases = new Set(months.map((p) => p.data_basis));
  if (bases.size === 1 && bases.has("actual")) return "actual";
  return bases.has("actual") ? "mixed" : "forecast";
}

function scPeriodLabelText() {
  const {year, start, end} = scRange();
  if (state.scMode === "quarter") return `Q${state.scQuarter} ${year} · ${monthName(start)}–${monthName(end)}`;
  if (state.scMode === "ytd") return `YTD ${year} · ${monthName(1)}–${monthName(end)}`;
  return `${monthName(start)} ${year}`;
}

function selectedPeriod() {
  const {year, month, start, end} = scRange();
  return state.periods.find((period) => period.year === year && period.month === month)
    || {year, month, data_basis: rangeBasis(year, start, end)};
}

// Step the selected period forward/back, honoring the current mode and staying
// within the months that actually have data.
function stepScPeriod(delta) {
  const periods = state.periods;
  if (!periods.length) return;
  const minY = Math.min(...periods.map((p) => p.year));
  const maxY = Math.max(...periods.map((p) => p.year));
  if (state.scMode === "quarter") {
    let idx = (state.scYear - minY) * 4 + (state.scQuarter - 1) + delta;
    idx = Math.max(0, Math.min(idx, (maxY - minY + 1) * 4 - 1));
    state.scYear = minY + Math.floor(idx / 4);
    state.scQuarter = (idx % 4) + 1;
  } else {
    let idx = (state.scYear - minY) * 12 + (state.scMonth - 1) + delta;
    idx = Math.max(0, Math.min(idx, (maxY - minY + 1) * 12 - 1));
    state.scYear = minY + Math.floor(idx / 12);
    state.scMonth = (idx % 12) + 1;
    state.scQuarter = Math.floor((state.scMonth - 1) / 3) + 1;
  }
  syncPeriodBar();
  loadDashboard();
}

function syncPeriodBar() {
  el("scPeriodLabel").textContent = scPeriodLabelText();
  document.querySelectorAll("#scModes button").forEach((b) =>
    b.setAttribute("aria-pressed", String(b.dataset.scmode === state.scMode)));
  el("scQuarters").hidden = state.scMode !== "quarter";
  document.querySelectorAll("#scQuarters button").forEach((b) =>
    b.setAttribute("aria-pressed", String(Number(b.dataset.scq) === state.scQuarter)));
  if (el("scYear").value !== String(state.scYear)) el("scYear").value = String(state.scYear);
}

function populateFilters() {
  const years = [...new Set(state.periods.map((period) => period.year))].sort((a, b) => b - a);
  el("scYear").replaceChildren(...years.map((year) => {
    const option = document.createElement("option");
    option.value = String(year); option.textContent = String(year);
    return option;
  }));
  const today = new Date();
  const current = state.periods.find((period) =>
    period.year === today.getFullYear() && period.month === today.getMonth() + 1)
    || state.periods[state.periods.length - 1];
  if (current) {
    state.scYear = current.year;
    state.scMonth = current.month;
    state.scQuarter = Math.floor((current.month - 1) / 3) + 1;
  }
  const hotelSelect = el("hotelSelect");
  state.hotels.forEach((hotel) => {
    const option = document.createElement("option");
    option.value = hotel.hotel_id;
    option.textContent = hotel.hotel_name;
    hotelSelect.append(option);
  });
}

function dailySignal(row) {
  // Forecast snapshots exist only near the stay date (older forecasts are
  // superseded by actuals), so they refine the signal but are not required.
  const valid = (value) => value != null && Number.isFinite(Number(value));
  const required = [
    row.actual_occupied_rooms, row.actual_rooms_revenue,
    row.occupied_rooms_vs_budget, row.rooms_revenue_vs_budget,
  ];
  if (!required.every(valid)) return "no-data";
  const hasForecast = valid(row.occupied_rooms_vs_forecast) && valid(row.rooms_revenue_vs_forecast);
  if (hasForecast && (Number(row.occupied_rooms_vs_forecast) < 0 || Number(row.rooms_revenue_vs_forecast) < 0)) return "bad";
  if (Number(row.occupied_rooms_vs_budget) < 0 || Number(row.rooms_revenue_vs_budget) < 0) return "watch";
  return "good";
}

function dailyMetricCell(value, forecastVariance, budgetVariance, formatter, varianceFormatter) {
  const cell = document.createElement("td");
  const stack = document.createElement("span");
  stack.className = "daily-metric";
  const actual = document.createElement("strong");
  actual.textContent = formatter(value);
  const forecast = document.createElement("small");
  forecast.textContent = `Fcst ${varianceFormatter(forecastVariance)}`;
  if (forecastVariance != null) forecast.className = Number(forecastVariance) >= 0 ? "positive" : "negative";
  const budget = document.createElement("small");
  budget.textContent = `Budget ${varianceFormatter(budgetVariance)}`;
  if (budgetVariance != null) budget.className = Number(budgetVariance) >= 0 ? "positive" : "negative";
  stack.append(actual, forecast, budget);
  cell.append(stack);
  return cell;
}

function aggregateDailyRows(rows) {
  const groups = new Map();
  rows.forEach((row) => {
    let group = groups.get(row.hotel_id);
    if (!group) {
      group = {hotel_id: row.hotel_id, hotel_name: row.hotel_name, date: row.date, rows: []};
      groups.set(row.hotel_id, group);
    }
    if (row.date > group.date) group.date = row.date;
    group.rows.push(row);
  });
  // Sum what exists rather than nulling the whole window: backfill gaps are
  // common, and a partial trailing total with a coverage note beats "no data".
  const sumOf = (list, key) => {
    let total = null;
    list.forEach((row) => {
      const value = Number(row[key]);
      if (row[key] != null && Number.isFinite(value)) total = (total ?? 0) + value;
    });
    return total;
  };
  const ratio = (numerator, denominator) =>
    numerator == null || denominator == null || denominator === 0 ? null : numerator / denominator;
  const baseline = (actual, variance) => (actual == null || variance == null ? null : actual - variance);
  const diff = (actual, base) => (actual == null || base == null ? null : actual - base);
  return [...groups.values()].map((group) => {
    const occupied = sumOf(group.rows, "actual_occupied_rooms");
    const available = sumOf(group.rows, "actual_available_rooms");
    const revenue = sumOf(group.rows, "actual_rooms_revenue");
    const roomsFcst = sumOf(group.rows, "occupied_rooms_vs_forecast");
    const roomsBudget = sumOf(group.rows, "occupied_rooms_vs_budget");
    const revenueFcst = sumOf(group.rows, "rooms_revenue_vs_forecast");
    const revenueBudget = sumOf(group.rows, "rooms_revenue_vs_budget");
    const fcstAvailable = baseline(available, sumOf(group.rows, "available_rooms_vs_forecast")) ?? available;
    const budgetAvailable = baseline(available, sumOf(group.rows, "available_rooms_vs_budget")) ?? available;
    const adr = ratio(revenue, occupied);
    const revpar = ratio(revenue, available);
    const occupancy = ratio(occupied, available);
    return {
      hotel_id: group.hotel_id, hotel_name: group.hotel_name, date: group.date,
      nights_with_data: group.rows.filter((row) => row.actual_rooms_revenue != null).length,
      actual_occupied_rooms: occupied,
      occupied_rooms_vs_forecast: roomsFcst,
      occupied_rooms_vs_budget: roomsBudget,
      actual_rooms_revenue: revenue,
      rooms_revenue_vs_forecast: revenueFcst,
      rooms_revenue_vs_budget: revenueBudget,
      actual_occupancy: occupancy,
      occupancy_vs_forecast: diff(occupancy, ratio(baseline(occupied, roomsFcst), fcstAvailable)),
      occupancy_vs_budget: diff(occupancy, ratio(baseline(occupied, roomsBudget), budgetAvailable)),
      actual_adr: adr,
      adr_vs_forecast: diff(adr, ratio(baseline(revenue, revenueFcst), baseline(occupied, roomsFcst))),
      adr_vs_budget: diff(adr, ratio(baseline(revenue, revenueBudget), baseline(occupied, roomsBudget))),
      actual_revpar: revpar,
      revpar_vs_forecast: diff(revpar, ratio(baseline(revenue, revenueFcst), fcstAvailable)),
      revpar_vs_budget: diff(revpar, ratio(baseline(revenue, revenueBudget), budgetAvailable)),
    };
  });
}

function renderDaily() {
  const rows = state.dailyDays > 1 ? aggregateDailyRows(state.dailyRows) : state.dailyRows;
  const start = shiftIsoDate(state.dailyEnd, -(state.dailyDays - 1));

  el("dailyRangeLabel").textContent = state.dailyDays === 1
    ? `Operating night: ${longDate(state.dailyEnd)}`
    : `${longDate(start)} through ${longDate(state.dailyEnd)}`;
  const dailyStatusMessage = state.dailyError || (rows.length
    ? ""
    : "No daily room facts are loaded for this window. Refresh the DailyExtended ingest before using this view.");
  el("dailyStatus").textContent = dailyStatusMessage;
  el("dailyStatus").hidden = !dailyStatusMessage;

  const headers = ["Property", "Status", "Rooms sold", "Occupancy", "ADR", "RevPAR", "Rooms revenue"];
  el("dailyTableHead").replaceChildren(...headers.map((label) => {
    const th = document.createElement("th"); th.scope = "col"; th.textContent = label; return th;
  }));

  const rank = {bad: 0, watch: 1, "no-data": 2, good: 3};
  const sorted = [...rows].sort((a, b) =>
    rank[dailySignal(a)] - rank[dailySignal(b)] ||
    Number(a.rooms_revenue_vs_forecast ?? Infinity) - Number(b.rooms_revenue_vs_forecast ?? Infinity) ||
    a.hotel_name.localeCompare(b.hotel_name)
  );
  state.dailyDrillOrder = sorted.map((row) => ({hotelId: row.hotel_id, date: row.date}));
  el("dailyTableBody").replaceChildren(...sorted.map((row) => {
    const tr = document.createElement("tr");
    tr.className = `daily-row ${dailySignal(row)}`;
    const hotelCell = document.createElement("td");
    const hotelButton = document.createElement("button");
    hotelButton.type = "button"; hotelButton.className = "daily-hotel";
    hotelButton.textContent = row.hotel_name;
    hotelButton.addEventListener("click", () => openDailyDrill(row.hotel_id, row.date));
    hotelCell.append(hotelButton);
    if (state.dailyDays > 1 && row.nights_with_data != null && row.nights_with_data < state.dailyDays) {
      const coverage = document.createElement("span");
      coverage.className = "daily-nights";
      coverage.textContent = `${row.nights_with_data}/${state.dailyDays} nights loaded`;
      hotelCell.append(coverage);
    }
    tr.append(hotelCell);
    const statusCell = document.createElement("td");
    const status = document.createElement("span");
    const signal = dailySignal(row);
    status.className = `daily-signal ${signal}`;
    status.textContent = signal === "bad" ? "Below forecast" : signal === "watch" ? "Below budget" : signal === "good" ? "On track" : "Incomplete";
    statusCell.append(status); tr.append(statusCell);
    tr.append(
      dailyMetricCell(row.actual_occupied_rooms, row.occupied_rooms_vs_forecast, row.occupied_rooms_vs_budget, number, signedNumber),
      dailyMetricCell(row.actual_occupancy, row.occupancy_vs_forecast, row.occupancy_vs_budget, percent, signedPoints),
      dailyMetricCell(row.actual_adr, row.adr_vs_forecast, row.adr_vs_budget, money2, signedCurrency),
      dailyMetricCell(row.actual_revpar, row.revpar_vs_forecast, row.revpar_vs_budget, money2, signedCurrency),
      dailyMetricCell(row.actual_rooms_revenue, row.rooms_revenue_vs_forecast, row.rooms_revenue_vs_budget, currency, signedCurrency),
    );
    return tr;
  }));
  el("dailyEmpty").hidden = rows.length > 0;
}

async function loadDaily() {
  if (!state.dailyEnd) {
    const hotelId = el("hotelSelect").value;
    const latestQuery = hotelId ? `?hotel_id=${encodeURIComponent(hotelId)}` : "";
    try {
      const latest = await api(`/api/v1/daily/latest${latestQuery}`);
      state.dailyEnd = latest.data.latest_date || null;
    } catch (error) {
      state.dailyEnd = null;
    }
    if (!state.dailyEnd) {
      const yesterday = new Date();
      yesterday.setDate(yesterday.getDate() - 1);
      state.dailyEnd = localIsoDate(yesterday);
    }
  }
  const version = ++state.dailyLoadVersion;
  const start = shiftIsoDate(state.dailyEnd, -(state.dailyDays - 1));
  const hotelId = el("hotelSelect").value;
  const hotelQuery = hotelId ? `&hotel_id=${encodeURIComponent(hotelId)}` : "";
  el("dailyStatus").hidden = false;
  el("dailyStatus").textContent = "Loading Daily Pulse.";
  state.dailyError = null;
  try {
    const response = await api(
      `/api/v1/daily?start=${encodeURIComponent(start)}&end=${encodeURIComponent(state.dailyEnd)}${hotelQuery}`
    );
    if (version !== state.dailyLoadVersion) return;
    state.dailyRows = response.data;
    state.dailyError = null;
    renderDaily();
  } catch (error) {
    if (version !== state.dailyLoadVersion) return;
    state.dailyRows = [];
    state.dailyError = error.message;
    renderDaily();
  }
}

async function openDailyDrill(hotelId, dateText) {
  const selected = parseIsoDate(dateText);
  state.dailyDrillHotelId = hotelId;
  state.dailyDrillYear = selected.getFullYear();
  state.dailyDrillMonth = selected.getMonth() + 1;
  const hotel = state.hotels.find((candidate) => candidate.hotel_id === hotelId);
  el("dailyDrillHotel").textContent = hotel?.hotel_name || "Hotel daily detail";
  const multiHotel = state.dailyDrillOrder.length > 1;
  el("dailyDrillPrevHotel").disabled = !multiHotel;
  el("dailyDrillNextHotel").disabled = !multiHotel;
  const drillSelect = el("dailyDrillHotelSelect");
  drillSelect.replaceChildren(...state.dailyDrillOrder.map((entry) => {
    const match = state.hotels.find((candidate) => candidate.hotel_id === entry.hotelId);
    const option = document.createElement("option");
    option.value = String(entry.hotelId);
    option.textContent = match?.hotel_name || String(entry.hotelId);
    return option;
  }));
  drillSelect.value = String(hotelId);
  drillSelect.disabled = !multiHotel;
  if (!el("dailyDrillDialog").open) el("dailyDrillDialog").showModal();
  const url = new URL(window.location.href);
  url.searchParams.set("view", "daily");
  url.searchParams.set("daily_hotel_id", String(hotelId));
  url.searchParams.set("date", dateText);
  window.history.replaceState({}, "", url);
  await loadDailyDrill();
}

async function loadDailyDrill() {
  const start = `${state.dailyDrillYear}-${String(state.dailyDrillMonth).padStart(2, "0")}-01`;
  const endDate = new Date(state.dailyDrillYear, state.dailyDrillMonth, 0);
  const end = localIsoDate(endDate);
  el("dailyDrillPeriod").textContent = "Loading month detail.";
  el("dailyMonthGrid").textContent = "Loading daily room facts.";
  try {
    const response = await api(
      `/api/v1/daily?start=${start}&end=${end}&hotel_id=${state.dailyDrillHotelId}`
    );
    state.dailyDrillRows = response.data;
    renderDailyDrill();
  } catch (error) {
    state.dailyDrillRows = [];
    el("dailyDrillPeriod").textContent = error.message;
    el("dailyMonthGrid").textContent = error.message;
  }
}

// ProfitSword keeps available rooms at full inventory and posts out-of-order
// rooms separately, so a tile only earns the tag when rooms are actually out.
// Posted nights only: the forecast dataset returns negative I00636 values on
// forward nights, so a forecast tile says nothing about inventory rather than
// claiming zero. A null count means the night predates collection, which is
// also not zero, and the month summary calls that out instead of the tiles.
const outOfOrderRooms = (row) => {
  const rooms = row.actual_out_of_order_rooms;
  return rooms == null || !Number.isFinite(Number(rooms)) ? null : Number(rooms);
};

function outOfOrderTag(row) {
  const rooms = outOfOrderRooms(row);
  if (rooms == null || rooms <= 0) return null;
  const tag = document.createElement("b");
  tag.className = "daily-ooo";
  tag.textContent = `${number(rooms)} OOO`;
  const sellable = row.actual_sellable_rooms == null
    ? "" : ` | ${number(row.actual_sellable_rooms)} sellable`;
  const occupancy = row.actual_sellable_occupancy == null
    ? "" : ` at ${percent(row.actual_sellable_occupancy)} occ`;
  tag.title = `${number(rooms)} rooms out of order${sellable}${occupancy}`;
  return tag;
}

// Summarizes posted nights only. A month still in the future has nothing to
// report yet, which is different from a posted month missing the statistic.
function outOfOrderMonthSummary(rows) {
  const posted = rows.filter((row) => row.actual_occupied_rooms != null);
  if (!posted.length) return "";
  const loaded = posted.filter((row) => outOfOrderRooms(row) != null);
  if (!loaded.length) return " | Out-of-order rooms not loaded for this month";
  const total = loaded.reduce((sum, row) => sum + outOfOrderRooms(row), 0);
  if (total <= 0) return " | No rooms out of order";
  const peak = loaded.reduce((worst, row) =>
    outOfOrderRooms(row) > outOfOrderRooms(worst) ? row : worst);
  const peakDay = new Intl.DateTimeFormat("en", {month: "short", day: "numeric"}).format(parseIsoDate(peak.date));
  return ` | Out of order: ${number(total)} room nights, avg ${number(total / loaded.length)}/night, ` +
    `peak ${number(outOfOrderRooms(peak))} on ${peakDay}`;
}

function renderDailyDrill() {
  const monthDate = new Date(state.dailyDrillYear, state.dailyDrillMonth - 1, 1);
  const daysInMonth = new Date(state.dailyDrillYear, state.dailyDrillMonth, 0).getDate();
  const monthLabel = new Intl.DateTimeFormat("en", {month: "long", year: "numeric"}).format(monthDate);
  el("dailyDrillPeriod").textContent =
    `${monthLabel} room performance${outOfOrderMonthSummary(state.dailyDrillRows)}`;
  const byDate = new Map(state.dailyDrillRows.map((row) => [row.date, row]));
  const todayText = localIsoDate(new Date());
  const cells = [];
  for (let index = 0; index < monthDate.getDay(); index += 1) {
    const blank = document.createElement("span"); blank.className = "daily-day blank"; cells.push(blank);
  }
  for (let day = 1; day <= daysInMonth; day += 1) {
    const dateText = `${state.dailyDrillYear}-${String(state.dailyDrillMonth).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
    const row = byDate.get(dateText);
    // A night is "actual" once occupied rooms have posted. Everything else with
    // a forecast is rooms still to be sold: shown, but deliberately inert.
    // A past night showing only a forecast is a gap in the feed, not a plan, so
    // it is called out rather than blending in with the future tiles.
    const hasActual = row != null && row.actual_occupied_rooms != null;
    const hasForecast = row != null && row.forecast_occupied_rooms != null;
    const isPast = dateText < todayText;
    const card = document.createElement("article");
    card.className = `daily-day ${hasActual ? dailySignal(row)
      : (hasForecast ? `forecast${isPast ? " unposted" : ""}` : "empty")}`;
    const dayLabel = document.createElement("strong"); dayLabel.textContent = String(day); card.append(dayLabel);
    if (hasActual) {
      const rooms = document.createElement("span"); rooms.textContent = `${number(row.actual_occupied_rooms)} rooms of ${number(row.actual_available_rooms)}`;
      const outOfOrder = outOfOrderTag(row);
      if (outOfOrder) rooms.append(" ", outOfOrder);
      const rate = document.createElement("span"); rate.textContent = `${percent(row.actual_occupancy)} occ | ${money2(row.actual_adr)} ADR`;
      const revenue = document.createElement("span"); revenue.textContent = `${currency(row.actual_rooms_revenue)} revenue`;
      const variance = document.createElement("small");
      variance.textContent = `Fcst ${signedNumber(row.occupied_rooms_vs_forecast)} rooms | ${signedCurrency(row.rooms_revenue_vs_forecast)}`;
      variance.className = Number(row.rooms_revenue_vs_forecast) >= 0 ? "positive" : "negative";
      card.append(rooms, rate, revenue, variance);
    } else if (hasForecast) {
      const rooms = document.createElement("span");
      rooms.textContent = `${number(row.forecast_occupied_rooms)} rooms of ${number(row.forecast_available_rooms)}`;
      const occupancy = document.createElement("span");
      occupancy.textContent = `${percent(row.forecast_occupancy)} occ`;
      const label = document.createElement("small");
      label.className = "daily-forecast-label";
      label.textContent = isPast ? "Forecast - not posted" : "Forecast";
      card.append(rooms, occupancy, label);
    } else {
      const empty = document.createElement("span"); empty.textContent = "No loaded data"; card.append(empty);
    }
    cells.push(card);
  }
  el("dailyMonthGrid").replaceChildren(...cells);
  const url = new URL(window.location.href);
  url.searchParams.set("date", `${state.dailyDrillYear}-${String(state.dailyDrillMonth).padStart(2, "0")}-01`);
  window.history.replaceState({}, "", url);
}

function defaultCporMonth(year) {
  const today = new Date();
  const months = state.periods.filter((period) => period.year === year).map((period) => period.month);
  if (year === today.getFullYear() && months.includes(today.getMonth() + 1)) return today.getMonth() + 1;
  return months.length ? Math.max(...months) : 1;
}

function setupCporControls() {
  const years = [...new Set(state.periods.map((period) => period.year))].sort((a, b) => b - a);
  if (state.cporYear == null || !years.includes(state.cporYear)) {
    state.cporYear = years.includes(new Date().getFullYear()) ? new Date().getFullYear() : years[0];
  }
  if (state.cporStartMonth == null) state.cporStartMonth = defaultCporMonth(state.cporYear);
  if (state.cporEndMonth == null) state.cporEndMonth = state.cporStartMonth;
  if (!el("cporYear").options.length) {
    el("cporYear").replaceChildren(...years.map((year) => {
      const option = document.createElement("option"); option.value = year; option.textContent = year; return option;
    }));
    [el("cporStartMonth"), el("cporEndMonth")].forEach((select) => {
      select.replaceChildren(...Array.from({length: 12}, (_, index) => {
        const option = document.createElement("option"); option.value = index + 1;
        option.textContent = monthName(index + 1); return option;
      }));
    });
  }
  el("cporYear").value = String(state.cporYear);
  el("cporStartMonth").value = String(state.cporStartMonth);
  el("cporEndMonth").value = String(state.cporEndMonth);
}

function selectedCporItems() {
  const selected = new Set(state.cporSelected);
  return state.cporItems.filter((item) => selected.has(item.item_tag));
}

// Selection applied immediately: no Compare gate, results recalculate on every change.
function applyCporSelection() {
  renderCporPills();
  renderCporCatalog();
  loadCpor();
}

function renderCporPicker() {
  renderCporPills();
  renderCporCatalog();
}

// Favorite pills plus any selected non-favorite lines, so the full basket is always visible.
function renderCporPills() {
  const selected = new Set(state.cporSelected);
  const favorites = state.cporItems.filter((item) => item.is_favorite);
  const favTags = new Set(favorites.map((item) => item.item_tag));
  const extras = state.cporItems.filter((item) => selected.has(item.item_tag) && !favTags.has(item.item_tag));
  const pills = [...favorites, ...extras];
  el("cporPills").replaceChildren(...pills.map((item) => {
    const on = selected.has(item.item_tag);
    const button = document.createElement("button"); button.type = "button";
    button.className = `cpor-pill${item.is_total ? " total" : ""}${on ? " on" : ""}`;
    button.setAttribute("aria-pressed", String(on));
    const name = document.createElement("span"); name.className = "cpor-pill-name"; name.textContent = item.display_name;
    button.append(name);
    if (item.is_total) { const tag = document.createElement("span"); tag.className = "cpor-pill-tag"; tag.textContent = "Total"; button.append(tag); }
    button.addEventListener("click", () => toggleCporItem(item));
    return button;
  }));
}

// Advanced search over non-favorite account lines (favorites already live as pills).
function renderCporCatalog() {
  const selected = new Set(state.cporSelected);
  const term = el("cporItemSearch").value.trim().toLowerCase();
  const favTags = new Set(state.cporItems.filter((item) => item.is_favorite).map((item) => item.item_tag));
  const available = state.cporItems.filter((item) => {
    if (favTags.has(item.item_tag)) return false;
    const haystack = `${item.display_name} ${item.description || ""} ${item.item_tag}`.toLowerCase();
    return !term || haystack.includes(term);
  });
  const visible = available.slice(0, 120);
  el("cporCatalogStatus").textContent = !term
    ? `Type to search ${number(available.length)} more account lines.`
    : available.length > visible.length
      ? `Showing the first ${visible.length} of ${available.length} matches. Refine to narrow.`
      : `Showing ${visible.length} match${visible.length === 1 ? "" : "es"}.`;
  el("cporCatalog").replaceChildren(...visible.map((item) => {
    const button = document.createElement("button"); button.type = "button";
    button.className = "cpor-item"; button.setAttribute("aria-pressed", String(selected.has(item.item_tag)));
    const name = document.createElement("strong"); name.textContent = item.display_name;
    if (item.is_total) {
      const total = document.createElement("span"); total.className = "total-label"; total.textContent = "Total"; name.append(total);
    }
    const detail = document.createElement("small");
    detail.textContent = `${item.item_tag} | ${number(item.hotel_count)} hotels`;
    button.append(name, detail);
    button.addEventListener("click", () => toggleCporItem(item));
    return button;
  }));
}

// Click a total -> it stands alone. Click a line while a total is selected -> replace the
// total. Click more lines -> stack the basket. Click a selected item -> remove it.
function toggleCporItem(item) {
  const selected = state.cporSelected;
  if (selected.includes(item.item_tag)) {
    state.cporSelected = selected.filter((tag) => tag !== item.item_tag);
  } else if (item.is_total) {
    state.cporSelected = [item.item_tag];
  } else if (selectedCporItems().some((chosen) => chosen.is_total)) {
    state.cporSelected = [item.item_tag];
  } else {
    state.cporSelected = [...selected, item.item_tag];
  }
  applyCporSelection();
}

async function loadCporCatalog() {
  const year = state.cporYear;
  el("cporCatalogStatus").textContent = "Loading the item catalog.";
  try {
    const response = await api(`/api/v1/cpor/items?year=${year}`);
    if (year !== state.cporYear) return;
    state.cporItems = response.data;
    state.cporCatalogYear = year;
    const valid = new Set(state.cporItems.map((item) => item.item_tag));
    state.cporSelected = [...new Set(state.cporSelected.filter((tag) => valid.has(tag)))];
    const selectedItems = selectedCporItems();
    if (selectedItems.some((item) => item.is_total) && selectedItems.length > 1) {
      state.cporSelected = [selectedItems.find((item) => item.is_total).item_tag];
    } else if (!state.cporSelected.length) {
      const defaultItem = state.cporItems.find((item) => item.item_tag === "TOTRMEX") ||
        state.cporItems.find((item) => item.is_favorite);
      if (defaultItem) state.cporSelected = [defaultItem.item_tag];
    }
    renderCporPicker();
    loadCpor();
  } catch (error) {
    state.cporItems = [];
    el("cporCatalogStatus").textContent = error.message;
  }
}

function setupCpor() {
  setupCporControls();
  if (state.cporCatalogYear !== state.cporYear) loadCporCatalog();
  else { renderCporPicker(); loadCpor(); }
}

function updateCporUrl() {
  const url = new URL(window.location.href);
  url.searchParams.set("view", "cpor");
  url.searchParams.set("year", String(state.cporYear));
  url.searchParams.set("start_month", String(state.cporStartMonth));
  url.searchParams.set("end_month", String(state.cporEndMonth));
  url.searchParams.delete("item_tag");
  url.searchParams.delete("workspace_hotel_id");
  url.searchParams.delete("month");
  url.searchParams.delete("from_month");
  url.searchParams.delete("through_month");
  state.cporSelected.forEach((tag) => url.searchParams.append("item_tag", tag));
  const hotelId = el("hotelSelect").value;
  if (hotelId) url.searchParams.set("hotel_id", hotelId); else url.searchParams.delete("hotel_id");
  window.history.replaceState({}, "", url);
}

async function loadCpor() {
  state.cporStartMonth = Number(el("cporStartMonth").value || state.cporStartMonth);
  state.cporEndMonth = Number(el("cporEndMonth").value || state.cporEndMonth);
  if (!state.cporSelected.length) {
    state.cporRows = []; renderCporResults();
    el("cporResultsStatus").textContent = "Choose at least one item."; return;
  }
  if (state.cporEndMonth < state.cporStartMonth) {
    el("cporResultsStatus").textContent = "Through month must be on or after From month."; return;
  }
  updateCporUrl();
  const version = ++state.cporLoadVersion;
  el("cporResultsStatus").textContent = "Loading weighted CPOR comparison.";
  const tags = state.cporSelected.map((tag) => `&item_tag=${encodeURIComponent(tag)}`).join("");
  const hotelId = el("hotelSelect").value;
  const hotelQuery = hotelId ? `&hotel_id=${encodeURIComponent(hotelId)}` : "";
  try {
    const response = await api(
      `/api/v1/cpor?year=${state.cporYear}&start_month=${state.cporStartMonth}` +
      `&end_month=${state.cporEndMonth}${tags}${hotelQuery}`
    );
    if (version !== state.cporLoadVersion) return;
    state.cporRows = response.data;
    renderCporResults();
    const basis = response.meta.data_basis === "mixed" ? "Mixed actual and forecast" :
      response.meta.data_basis === "actual" ? "Certified actual" : "Primary forecast";
    el("cporResultsStatus").textContent =
      `${selectedCporItems().map((item) => item.display_name).join(" + ")} | ` +
      `${monthName(state.cporStartMonth)} through ${monthName(state.cporEndMonth)} ${state.cporYear} | ` +
      `${basis} | CPOR uses summed cost divided by summed occupied rooms.`;
  } catch (error) {
    if (version !== state.cporLoadVersion) return;
    state.cporRows = []; renderCporResults(); el("cporResultsStatus").textContent = error.message;
  }
}

function renderCporResults() {
  const headers = [
    "Property", "Coverage", "Current $", "Current CPOR", "Budget $", "Budget CPOR",
    "Variance $", "Variance CPOR", "Prior year CPOR", "Occupied rooms",
  ];
  el("cporTableHead").replaceChildren(...headers.map((label) => {
    const th = document.createElement("th"); th.scope = "col"; th.textContent = label; return th;
  }));
  const sorted = [...state.cporRows].sort((a, b) =>
    Number(b.cpor_variance ?? -Infinity) - Number(a.cpor_variance ?? -Infinity) ||
    a.hotel_name.localeCompare(b.hotel_name)
  );
  el("cporTableBody").replaceChildren(...sorted.map((row) => {
    const tr = document.createElement("tr");
    const hotelCell = document.createElement("td");
    const hotelButton = document.createElement("button"); hotelButton.type = "button";
    hotelButton.className = "cpor-hotel"; hotelButton.textContent = row.hotel_name;
    hotelButton.addEventListener("click", () => {
      state.outlookYear = state.cporYear;
      openHotelDetail(row.hotel_id, state.cporEndMonth, state.cporStartMonth, state.cporEndMonth);
    });
    hotelCell.append(hotelButton); tr.append(hotelCell);
    const coverageCell = document.createElement("td");
    const coverage = document.createElement("span");
    const complete = row.current_complete && row.budget_complete && row.prior_year_complete;
    coverage.className = `cpor-availability${complete ? "" : " missing"}`;
    coverage.textContent = complete ? "Complete" : "Missing input";
    coverageCell.append(coverage); tr.append(coverageCell);
    [
      currency(row.current_cost), money2(row.current_cpor), currency(row.budget_cost),
      money2(row.budget_cpor), signedCurrency(row.cost_variance), signedMoney2(row.cpor_variance),
      money2(row.prior_year_cpor), number(row.current_rooms),
    ].forEach((value) => { const td = document.createElement("td"); td.textContent = value; tr.append(td); });
    return tr;
  }));
  el("cporEmpty").hidden = sorted.length > 0;
}

async function loadDashboard() {
  const version = ++state.loadVersion;
  const {year, start, end} = scRange();
  if (!year) return;
  const hotelId = el("hotelSelect").value;
  const hotelQuery = hotelId ? `&hotel_id=${encodeURIComponent(hotelId)}` : "";
  setBusy("Loading scorecard data.");
  try {
    const scorecard = await api(`/api/v1/scorecard?year=${year}&start_month=${start}&end_month=${end}${hotelQuery}`);
    if (version !== state.loadVersion) return;
    state.rows = scorecard.data.map((row) => ({
      ...row,
      occupied_rooms_vs_budget: row.current_occupied_rooms != null && row.budget_occupied_rooms != null
        ? row.current_occupied_rooms - row.budget_occupied_rooms
        : null,
    }));
    state.history = [];
    render();
  } catch (error) {
    if (version !== state.loadVersion) return;
    el("basisPill").textContent = "Unavailable";
    el("basisText").textContent = error.message;
    el("emptyState").textContent = error.message;
    return;
  }
  el("trendChart").textContent = "Loading the year trend.";
  el("trendSummary").textContent = "Scorecard is ready";
  try {
    const history = await api(`/api/v1/scorecard/history?year=${year}${hotelQuery}`);
    if (version !== state.loadVersion) return;
    state.history = history.data;
    renderTrend();
  } catch (error) {
    if (version !== state.loadVersion) return;
    el("trendChart").textContent = `Trend unavailable: ${error.message}`;
    el("trendSummary").textContent = "Scorecard is ready";
  }
}

async function setupPace() {
  if (!state.paceSnapshots.length) {
    el("paceStatus").textContent = "Loading available snapshots.";
    try {
      const response = await api("/api/v1/pace/snapshots");
      state.paceSnapshots = response.data;
      const current = el("paceAsOf");
      const comparison = el("paceCompareAsOf");
      [current, comparison].forEach((select) => {
        select.replaceChildren(...state.paceSnapshots.map((snapshot) => {
          const option = document.createElement("option");
          option.value = snapshot.as_of_date;
          option.textContent = snapshot.as_of_date;
          return option;
        }));
      });
      if (state.paceSnapshots.length > 1) comparison.selectedIndex = 1;
      const latest = state.paceSnapshots[0];
      if (latest) {
        el("paceStart").value = latest.coverage_start;
        el("paceEnd").value = latest.coverage_end;
      }
    } catch (error) {
      el("paceStatus").textContent = error.message;
      return;
    }
  }
  if (state.paceSnapshots.length < 2) {
    el("paceStatus").textContent = "At least two loaded snapshots are required.";
    return;
  }
  loadPace();
}

async function loadPace() {
  const start = el("paceStart").value;
  const end = el("paceEnd").value;
  const asOf = el("paceAsOf").value;
  const compareAsOf = el("paceCompareAsOf").value;
  const hotelId = el("hotelSelect").value;
  if (!start || !end || !asOf || !compareAsOf) return;
  el("paceStatus").textContent = "Loading booking pace comparison.";
  const hotelQuery = hotelId ? `&hotel_id=${encodeURIComponent(hotelId)}` : "";
  try {
    const response = await api(
      `/api/v1/pace?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}` +
      `&as_of=${encodeURIComponent(asOf)}&compare_as_of=${encodeURIComponent(compareAsOf)}${hotelQuery}`
    );
    state.paceRows = response.data;
    renderPace();
  } catch (error) {
    el("paceStatus").textContent = error.message;
  }
}

function renderBasis() {
  const {year, start, end} = scRange();
  const basis = rangeBasis(year, start, end);
  const label = scPeriodLabelText();
  el("basisBanner").classList.toggle("open", basis !== "actual");
  if (basis === "actual") {
    el("basisPill").textContent = "Certified actual";
    el("basisText").textContent = `${label} is accounting-certified. All current measures use actual.`;
    el("revenueBasis").textContent = "Certified actual basis";
  } else if (basis === "mixed") {
    el("basisPill").textContent = "Mixed basis";
    el("basisText").textContent = `${label} mixes certified actual and open forecast months.`;
    el("revenueBasis").textContent = "Mixed actual and forecast basis";
  } else {
    el("basisPill").textContent = "Open forecast";
    el("basisText").textContent = `${label} is open. All current measures use the primary forecast.`;
    el("revenueBasis").textContent = "Primary forecast basis";
  }
}

function renderSummary() {
  const rows = state.rows;
  const revenue = rows.reduce((sum, row) => sum + (Number(row.current_revenue) || 0), 0);
  const gop = rows.reduce((sum, row) => sum + (Number(row.current_gop) || 0), 0);
  el("overallScore").textContent = number(average(rows, "overall_score"), 1);
  el("financialScore").textContent = number(average(rows, "financial_score"), 1);
  el("totalRevenue").textContent = currency(revenue);
  el("gopMargin").textContent = revenue ? percent(gop / revenue) : "--";
  el("propertyCount").textContent = number(rows.length);
}

const columns = {
  scorecard: [
    ["Property", "hotel_name", "text"], ["Score", "overall_score", "score"],
    ["Revenue vs budget", "score_revenue_vs_budget", "pass"], ["Revenue vs LY", "score_revenue_vs_last_year", "pass"],
    ["GOP margin vs budget", "score_gop_vs_budget", "pass"], ["GOP margin vs LY", "score_gop_vs_last_year", "pass"],
    ["Labor vs budget", "score_labor_vs_budget", "pass"], ["Labor vs LY", "score_labor_vs_last_year", "pass"],
    ["GOP efficiency", "score_gop_efficiency", "pass"],
  ],
  cpor: [
    ["Property", "hotel_name", "text"], ["Current CPOR", "current_rooms_cpor", "money2"],
    ["Budget CPOR", "budget_rooms_cpor", "money2"], ["Variance to budget", "rooms_cpor_vs_budget_amount", "money2"],
    ["Last year CPOR", "last_year_rooms_cpor", "money2"], ["Variance to LY", "rooms_cpor_vs_last_year_amount", "money2"],
  ],
  labor: [
    ["Property", "hotel_name", "text"], ["Current labor CPOR", "current_rooms_labor_cpor", "money2"],
    ["Budget labor CPOR", "budget_rooms_labor_cpor", "money2"], ["Variance to budget", "rooms_labor_cpor_vs_budget_amount", "money2"],
    ["Last year labor CPOR", "last_year_rooms_labor_cpor", "money2"], ["Variance to LY", "rooms_labor_cpor_vs_last_year_amount", "money2"],
  ],
  data: [
    ["Property", "hotel_name", "text"], ["Current revenue", "current_revenue", "currency"],
    ["Budget revenue", "budget_revenue", "currency"], ["Rev var to budget", "revenue_variance", "signedCurrency"],
    ["Current GOP", "current_gop", "currency"], ["Budget GOP", "budget_gop", "currency"],
    ["GOP var to budget", "gop_variance", "signedCurrency"], ["Occupied rooms", "current_occupied_rooms", "number"],
    ["Occ rooms var", "occupied_rooms_vs_budget", "signedNumber"], ["Basis", "data_basis", "basis"],
  ],
};

function cellContent(cell, value, type) {
  if (type === "pass") {
    const badge = document.createElement("span");
    badge.className = `metric-badge ${value ? "pass" : "review"}`;
    badge.textContent = value ? "Pass" : "Review";
    cell.append(badge);
  } else if (type === "score") {
    const chip = document.createElement("span");
    chip.className = "score-chip";
    chip.textContent = `${number(value)} / 11`;
    cell.append(chip);
  } else if (type === "currency") cell.textContent = currency(value);
  else if (type === "money2") cell.textContent = money2(value);
  else if (type === "number") cell.textContent = number(value);
  else if (type === "signedCurrency") cell.textContent = signedCurrency(value);
  else if (type === "signedNumber") cell.textContent = signedNumber(value);
  else if (type === "basis") cell.textContent = value === "actual" ? "Actual" : "Forecast";
  else cell.textContent = value ?? "--";
  if ((type === "money2" || type === "currency") && Number(value) < 0) cell.classList.add("negative");
  if ((type === "signedCurrency" || type === "signedNumber") && value != null) {
    cell.classList.add(Number(value) >= 0 ? "positive" : "negative");
  }
}

// Hybrid scorecard: each of the 11 balanced-scorecard drivers shown in its most
// legible unit (index %, margin points, CPOR dollars, index number, or raw score),
// colored by the same pass/fail flag that feeds the 0-11 roll-up score.
const scPct = (index) => (index == null || index === 0 ? null : signedPercent(index - 1));
const scPtsFrom = (current, base) => (current == null || base == null ? null : signedPoints(current - base));
const scDollars = (amount) => (amount == null ? null : signedMoney2(amount));

const scorecardMetrics = [
  {label: "Rev vs Bud", tip: "Current revenue vs budget (% over/under)", text: (r) => scPct(r.revenue_vs_budget_index), flag: (r) => r.score_revenue_vs_budget},
  {label: "Rev vs LY", tip: "Current revenue vs last year (% over/under)", text: (r) => scPct(r.revenue_vs_last_year_index), flag: (r) => r.score_revenue_vs_last_year},
  {label: "GOPm vs Bud", tip: "GOP margin vs budget, in points", text: (r) => scPtsFrom(r.current_gop_margin, r.budget_gop_margin), flag: (r) => r.score_gop_vs_budget},
  {label: "GOPm vs LY", tip: "GOP margin vs last year, in points", text: (r) => scPtsFrom(r.current_gop_margin, r.last_year_gop_margin), flag: (r) => r.score_gop_vs_last_year},
  {label: "Labor vs Bud", tip: "Rooms labor CPOR vs budget ($; + = under budget)", text: (r) => scDollars(r.rooms_labor_cpor_vs_budget_amount), flag: (r) => r.score_labor_vs_budget},
  {label: "Labor vs LY", tip: "Rooms labor CPOR vs last year ($; + = better)", text: (r) => scDollars(r.rooms_labor_cpor_vs_last_year_amount), flag: (r) => r.score_labor_vs_last_year},
  {label: "GOP eff", tip: "GOP efficiency (flow-through); target 50%", text: (r) => (r.gop_efficiency == null ? null : percent(r.gop_efficiency)), flag: (r) => r.score_gop_efficiency},
  {label: "RevPAR idx", tip: "RevPAR index vs comp set (100 = parity)", text: (r) => (r.revpar_index == null ? null : number(r.revpar_index, 1)), flag: (r) => r.score_revpar_index},
  {label: "RevPAR Δ", tip: "RevPAR index change vs prior period", text: (r) => (r.revpar_index_change == null ? null : signedSourcePercent(r.revpar_index_change)), flag: (r) => r.score_revpar_change},
  {label: "ITR", tip: "Intent to Recommend; target 70", text: (r) => (r.intent_to_recommend_score == null ? null : number(r.intent_to_recommend_score, 0)), flag: (r) => r.score_intent_to_recommend},
  {label: "Stay", tip: "Stay score; target 80", text: (r) => (r.stay_score == null ? null : number(r.stay_score, 0)), flag: (r) => r.score_stay},
];

function scoreCell(metric, row) {
  const td = document.createElement("td");
  const span = document.createElement("span");
  const text = metric.text(row);
  if (text == null) {
    span.className = "sc-val nodata";
    span.textContent = "--";
  } else {
    span.className = `sc-val ${Number(metric.flag(row)) >= 1 ? "pass" : "review"}`;
    span.textContent = text;
  }
  td.append(span);
  return td;
}

// Portfolio totals: dollars and rooms are summed, margins/CPORs/indices are
// recomputed from those sums (weighted, never an average of averages), and the
// non-additive market and guest metrics are averaged across the properties that
// reported them. The 0-11 flags are then re-derived with the same thresholds the
// server uses, so the totals row reads exactly like a property row.
function portfolioRow(rows) {
  if (!rows.length) return null;
  const sum = (key) => rows.reduce((total, row) => total + (Number(row[key]) || 0), 0);
  // A last-year comparison only counts when every property has one. Summing the
  // properties that do against a full-portfolio current would compare part of
  // last year with all of this one.
  const fullLastYear = rows.every((row) => Number(row.has_last_year) === 1);
  const sumLastYear = (key) => (fullLastYear ? sum(key) : null);
  const div0 = (numerator, denominator) => (numerator == null || !denominator ? 0 : numerator / denominator);
  const avg = (key) => {
    const values = rows.map((row) => row[key]).filter((value) => value != null).map(Number);
    return values.length ? values.reduce((total, value) => total + value, 0) / values.length : null;
  };

  const currentRevenue = sum("current_revenue");
  const budgetRevenue = sum("budget_revenue");
  const lastYearRevenue = sumLastYear("last_year_revenue");
  const currentGop = sum("current_gop");
  const budgetGop = sum("budget_gop");
  const lastYearGop = sumLastYear("last_year_gop");
  const currentRooms = sum("current_occupied_rooms");
  const budgetRooms = sum("budget_occupied_rooms");
  const lastYearRooms = sumLastYear("last_year_occupied_rooms");
  const currentLabor = sum("current_rooms_labor");
  const budgetLabor = sum("budget_rooms_labor");
  const lastYearLabor = sumLastYear("last_year_rooms_labor");

  const currentGopMargin = div0(currentGop, currentRevenue);
  const budgetGopMargin = div0(budgetGop, budgetRevenue);
  const lastYearGopMargin = fullLastYear ? div0(lastYearGop, lastYearRevenue) : null;
  const currentLaborCpor = div0(currentLabor, currentRooms);
  const budgetLaborCpor = div0(budgetLabor, budgetRooms);
  const lastYearLaborCpor = fullLastYear ? div0(lastYearLabor, lastYearRooms) : null;

  const laborIndex = (comparison) => (
    !comparison || !currentLaborCpor ? null : comparison / currentLaborCpor
  );
  const revenueDelta = currentRevenue - budgetRevenue;
  const gopDelta = currentGop - budgetGop;
  // Same 100 dollar deadband and sign handling as vw_scorecard_metrics.
  const gopEfficiency = Math.abs(revenueDelta) < 100 ? null
    : (revenueDelta > 0 ? gopDelta / revenueDelta : 1 - (gopDelta / revenueDelta));

  const revparIndex = avg("revpar_index");
  const revparChange = avg("revpar_index_change");
  const intent = avg("intent_to_recommend_score");
  const stay = avg("stay_score");
  const flag = (value, threshold) => (value != null && value >= threshold ? 1 : 0);

  const totals = {
    hotel_name: "Portfolio total",
    current_revenue: currentRevenue,
    budget_revenue: budgetRevenue,
    current_gop: currentGop,
    current_gop_margin: currentGopMargin,
    budget_gop_margin: budgetGopMargin,
    last_year_gop_margin: lastYearGopMargin,
    revenue_vs_budget_index: div0(currentRevenue, budgetRevenue),
    revenue_vs_last_year_index: fullLastYear ? div0(currentRevenue, lastYearRevenue) : null,
    rooms_labor_cpor_vs_budget_amount: budgetLaborCpor - currentLaborCpor,
    rooms_labor_cpor_vs_last_year_amount: fullLastYear ? lastYearLaborCpor - currentLaborCpor : null,
    gop_efficiency: gopEfficiency,
    revpar_index: revparIndex,
    revpar_index_change: revparChange,
    intent_to_recommend_score: intent,
    stay_score: stay,
  };
  totals.score_revenue_vs_budget = flag(totals.revenue_vs_budget_index, 1);
  totals.score_revenue_vs_last_year = flag(totals.revenue_vs_last_year_index, 1);
  totals.score_gop_vs_budget = flag(div0(currentGopMargin, budgetGopMargin), 1);
  totals.score_gop_vs_last_year = flag(fullLastYear ? div0(currentGopMargin, lastYearGopMargin) : null, 1);
  totals.score_labor_vs_budget = flag(laborIndex(budgetLaborCpor), 0.001);
  totals.score_labor_vs_last_year = flag(laborIndex(lastYearLaborCpor), 0.001);
  totals.score_gop_efficiency = flag(gopEfficiency, 0.5);
  totals.score_revpar_index = flag(revparIndex, 100);
  totals.score_revpar_change = flag(revparChange, 0.001);
  totals.score_intent_to_recommend = flag(intent, 70);
  totals.score_stay = flag(stay, 80);
  totals.overall_score = scorecardMetrics.reduce((total, metric) => total + Number(metric.flag(totals)), 0);
  return totals;
}

function renderScorecardTotals(rows) {
  const foot = el("tableFoot");
  // A single property is already its own total, so the row would only repeat it.
  const totals = rows.length > 1 ? portfolioRow(rows) : null;
  if (!totals) {
    foot.replaceChildren();
    return;
  }
  const tr = document.createElement("tr");
  const labelTd = document.createElement("td");
  labelTd.textContent = `Portfolio total (${rows.length})`;
  tr.append(labelTd);
  const scoreTd = document.createElement("td");
  cellContent(scoreTd, totals.overall_score, "score");
  const met = rows.reduce((total, row) => total + (Number(row.overall_score) || 0), 0);
  scoreTd.title = `Portfolio scored on combined results. Properties met ${met} of ${rows.length * 11} targets.`;
  tr.append(scoreTd);
  scorecardMetrics.forEach((metric) => tr.append(scoreCell(metric, totals)));
  foot.replaceChildren(tr);
}

function renderTable() {
  const config = columns[state.view];
  el("tableTitle").textContent = state.view === "labor" ? "Rooms labor" : state.view === "cpor" ? "CPOR" : state.view === "data" ? "Source data" : "Scorecard";
  el("scSummaryToggle").hidden = state.view !== "scorecard";
  let rows = [...state.rows];
  rows.sort(state.view === "scorecard"
    ? (a, b) => Number(a.financial_score) - Number(b.financial_score) || a.hotel_name.localeCompare(b.hotel_name)
    : (a, b) => a.hotel_name.localeCompare(b.hotel_name));

  const head = el("tableHead");
  const body = el("tableBody");
  if (state.view === "scorecard") {
    const heads = [{label: "Property"}, {label: "Score", tip: "Balanced scorecard: count of 11 targets met"}, ...scorecardMetrics];
    head.replaceChildren(...heads.map((meta) => {
      const th = document.createElement("th"); th.scope = "col"; th.textContent = meta.label;
      if (meta.tip) th.title = meta.tip;
      return th;
    }));
    body.replaceChildren(...rows.map((row) => {
      const tr = document.createElement("tr");
      const nameTd = document.createElement("td");
      const nameButton = document.createElement("button");
      nameButton.type = "button"; nameButton.className = "sc-hotel";
      nameButton.textContent = row.hotel_name;
      nameButton.addEventListener("click", () => {
        const period = selectedPeriod();
        if (!period) return;
        state.outlookYear = period.year;
        openHotelDetail(row.hotel_id, period.month);
      });
      nameTd.append(nameButton); tr.append(nameTd);
      const scoreTd = document.createElement("td"); cellContent(scoreTd, row.overall_score, "score"); tr.append(scoreTd);
      scorecardMetrics.forEach((metric) => tr.append(scoreCell(metric, row)));
      return tr;
    }));
    renderScorecardTotals(rows);
  } else {
    el("tableFoot").replaceChildren();
    head.replaceChildren(...config.map(([label]) => {
      const th = document.createElement("th"); th.scope = "col"; th.textContent = label; return th;
    }));
    body.replaceChildren(...rows.map((row) => {
      const tr = document.createElement("tr");
      config.forEach(([, key, type]) => {
        const td = document.createElement("td"); cellContent(td, row[key], type); tr.append(td);
      });
      return tr;
    }));
  }
  el("emptyState").hidden = rows.length > 0;
  el("emptyState").textContent = "No scorecard rows match this selection.";
}

function renderPace() {
  const rows = state.paceRows;
  const total = (key) => rows.reduce((sum, row) => sum + (Number(row[key]) || 0), 0);
  el("paceRooms").textContent = number(total("room_nights"));
  el("paceRoomPickup").textContent = signedNumber(total("pickup_room_nights"));
  el("paceRevenue").textContent = currency(total("room_revenue"));
  el("paceRevenuePickup").textContent = signedCurrency(total("pickup_room_revenue"));
  el("pacePropertyCount").textContent = number(rows.length);
  el("paceRoomPickup").className = total("pickup_room_nights") >= 0 ? "positive" : "negative";
  el("paceRevenuePickup").className = total("pickup_room_revenue") >= 0 ? "positive" : "negative";
  el("paceStatus").textContent = `${el("paceAsOf").value} compared with ${el("paceCompareAsOf").value} for stays ${el("paceStart").value} through ${el("paceEnd").value}.`;

  const config = [
    ["Property", "hotel_name", "text"], ["Current rooms", "room_nights", "number"],
    ["Prior rooms", "previous_room_nights", "number"], ["Room pickup", "pickup_room_nights", "signedNumber"],
    ["Current revenue", "room_revenue", "currency"], ["Prior revenue", "previous_room_revenue", "currency"],
    ["Revenue pickup", "pickup_room_revenue", "signedCurrency"], ["Definite rooms", "definite_room_nights", "number"],
    ["Tentative rooms", "tentative_room_nights", "number"],
  ];
  const head = el("paceTableHead");
  head.replaceChildren(...config.map(([label]) => {
    const th = document.createElement("th"); th.scope = "col"; th.textContent = label; return th;
  }));
  const sorted = [...rows].sort((a, b) => Number(a.pickup_room_nights) - Number(b.pickup_room_nights));
  el("paceTableBody").replaceChildren(...sorted.map((row) => {
    const tr = document.createElement("tr");
    config.forEach(([, key, type]) => {
      const td = document.createElement("td");
      if (type === "signedNumber") td.textContent = signedNumber(row[key]);
      else if (type === "signedCurrency") td.textContent = signedCurrency(row[key]);
      else cellContent(td, row[key], type);
      if ((type === "signedNumber" || type === "signedCurrency") && row[key] != null) {
        td.classList.add(Number(row[key]) >= 0 ? "positive" : "negative");
      }
      tr.append(td);
    });
    return tr;
  }));
  el("paceEmptyState").hidden = rows.length > 0;
}

function renderTrend() {
  const grouped = new Map();
  state.history.forEach((row) => {
    if (!grouped.has(row.month)) grouped.set(row.month, []);
    grouped.get(row.month).push(row);
  });
  const points = [...grouped.entries()].sort(([a], [b]) => a - b).map(([month, rows]) => ({month, value: average(rows, "financial_score")}));
  const chart = el("trendChart");
  chart.replaceChildren();
  if (!points.length) { chart.textContent = "No history is available for this selection."; return; }
  const width = 1000, height = 190, left = 35, right = 20, top = 16, bottom = 28;
  const innerW = width - left - right, innerH = height - top - bottom;
  const x = (index) => left + (points.length === 1 ? innerW / 2 : index * innerW / (points.length - 1));
  const y = (value) => top + innerH - (Number(value) / 7) * innerH;
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg"); svg.setAttribute("viewBox", `0 0 ${width} ${height}`); svg.setAttribute("role", "img");
  const title = document.createElementNS(ns, "title"); title.textContent = "Average monthly financial score out of seven"; svg.append(title);
  const defs = document.createElementNS(ns, "defs"); defs.innerHTML = '<linearGradient id="scoreArea" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#168b83" stop-opacity=".24"/><stop offset="1" stop-color="#168b83" stop-opacity="0"/></linearGradient>'; svg.append(defs);
  [0, 3.5, 7].forEach((tick) => {
    const line = document.createElementNS(ns, "line"); line.setAttribute("x1", left); line.setAttribute("x2", width - right); line.setAttribute("y1", y(tick)); line.setAttribute("y2", y(tick)); line.setAttribute("class", "chart-grid"); svg.append(line);
  });
  const path = points.map((point, index) => `${index ? "L" : "M"}${x(index)},${y(point.value)}`).join(" ");
  const area = document.createElementNS(ns, "path"); area.setAttribute("d", `${path} L${x(points.length - 1)},${top + innerH} L${x(0)},${top + innerH} Z`); area.setAttribute("class", "chart-area"); svg.append(area);
  const line = document.createElementNS(ns, "path"); line.setAttribute("d", path); line.setAttribute("class", "chart-line"); svg.append(line);
  points.forEach((point, index) => {
    const circle = document.createElementNS(ns, "circle"); circle.setAttribute("cx", x(index)); circle.setAttribute("cy", y(point.value)); circle.setAttribute("r", 4); circle.setAttribute("class", "chart-point"); svg.append(circle);
    const label = document.createElementNS(ns, "text"); label.setAttribute("x", x(index)); label.setAttribute("y", height - 7); label.setAttribute("text-anchor", "middle"); label.setAttribute("class", "chart-label"); label.textContent = monthName(point.month); svg.append(label);
    const value = document.createElementNS(ns, "text"); value.setAttribute("x", x(index)); value.setAttribute("y", y(point.value) - 10); value.setAttribute("text-anchor", "middle"); value.setAttribute("class", "chart-value"); value.textContent = number(point.value, 1); svg.append(value);
  });
  chart.append(svg);
  const latest = points[points.length - 1];
  el("trendSummary").textContent = `${monthName(latest.month)} average: ${number(latest.value, 1)} of 7`;
}

function outlookRange() {
  const start = state.outlookHorizon === "year" ? 1 : state.outlookStartMonth;
  let end = start;
  if (state.outlookHorizon === "three") end = Math.min(12, start + 2);
  if (state.outlookHorizon === "rest" || state.outlookHorizon === "year") end = 12;
  return {start, end};
}

function setupOutlook() {
  if (state.outlookStartMonth == null) {
    const today = new Date();
    const currentYear = today.getFullYear();
    if (state.outlookYear == null) {
      state.outlookYear = state.periods.some((period) => period.year === currentYear)
        ? currentYear : Math.max(...state.periods.map((period) => period.year));
    }
    state.outlookStartMonth = state.outlookYear === currentYear ? today.getMonth() + 1 : 1;
    el("outlookMonth").replaceChildren(...Array.from({length: 12}, (_, index) => {
      const option = document.createElement("option");
      option.value = index + 1;
      option.textContent = new Intl.DateTimeFormat("en", {month: "long"}).format(new Date(2020, index, 1));
      return option;
    }));
    el("outlookMonth").value = state.outlookStartMonth;
  }
  loadOutlook();
}

async function loadOutlook() {
  const {start, end} = outlookRange();
  const hotelId = el("hotelSelect").value;
  const hotelQuery = hotelId ? `&hotel_id=${encodeURIComponent(hotelId)}` : "";
  el("outlookPolicy").textContent = "Loading hotel outlook.";
  try {
    const response = await api(
      `/api/v1/outlook?year=${state.outlookYear}&start_month=${start}&end_month=${end}${hotelQuery}`
    );
    state.outlookRows = response.data;
    el("outlookPolicy").textContent =
      "Forecast updates are expected every Thursday. Update tracking reads the next two " +
      "months only: the in-progress month absorbs actuals nightly, so it always looks changed. " +
      "Gold means nobody has updated it in 7+ days, red means 14+ days.";
    renderOutlook();
  } catch (error) {
    state.outlookRows = [];
    el("outlookPolicy").textContent = error.message;
    renderOutlook();
  }
}

function outlookSignal(row) {
  const required = [
    row.budget_revenue, row.budget_gop,
    row.revenue_variance, row.gop_variance,
  ];
  if (required.some((value) => value == null || !Number.isFinite(Number(value)))) {
    return "no-data";
  }
  const revenue = Number(row.revenue_variance);
  const gop = Number(row.gop_variance);
  if (revenue < 0 && gop < 0) return "bad";
  if (revenue < 0 || gop < 0) return "watch";
  return "good";
}

// Reads the forward months only (see query.outlook): the in-progress month's
// forecast absorbs actuals nightly, so its "change" is not a human edit. Emphasis
// is inverted on purpose -- an untouched forecast is the exception worth seeing.
function freshnessText(rows) {
  const required = rows.filter((row) => row.forecast_refresh_required);
  if (!required.length) return {text: "--", className: "quiet"};
  const oldest = required.reduce((worst, row) => {
    const age = row.forecast_age_days;
    return age != null && (worst == null || age > worst) ? age : worst;
  }, null);
  if (required.some((row) => row.forecast_freshness_status === "unknown")) {
    return {text: "Never updated", className: "stale"};
  }
  if (required.some((row) => row.forecast_freshness_status === "confirmation_needed")) {
    return {text: `Not updated ${oldest}d`, className: "stale"};
  }
  if (required.some((row) => row.forecast_freshness_status === "overdue")) {
    return {text: `Not updated ${oldest}d`, className: "overdue"};
  }
  const latest = required.map((row) => row.forecast_last_changed_at).filter(Boolean).sort().at(-1);
  return {
    text: latest ? `Updated ${new Date(latest).toLocaleDateString("en-US", {month: "short", day: "numeric"})}` : "Updated",
    className: "current",
  };
}

function renderOutlook() {
  const {start, end} = outlookRange();
  const visibleMonths = Array.from({length: end - start + 1}, (_, index) => start + index);
  const head = ["Property", "Forecast updated", ...visibleMonths.map(monthName)];
  el("outlookHead").replaceChildren(...head.map((label) => {
    const th = document.createElement("th"); th.scope = "col"; th.textContent = label; return th;
  }));

  const grouped = new Map();
  state.outlookRows.forEach((row) => {
    if (!grouped.has(row.hotel_id)) grouped.set(row.hotel_id, []);
    grouped.get(row.hotel_id).push(row);
  });
  const hotelRows = [...grouped.values()].sort((a, b) => a[0].hotel_name.localeCompare(b[0].hotel_name));
  el("outlookBody").replaceChildren(...hotelRows.map((rows) => {
    const byMonth = new Map(rows.map((row) => [row.month, row]));
    const tr = document.createElement("tr");
    const hotelCell = document.createElement("td");
    const hotelButton = document.createElement("button");
    hotelButton.type = "button"; hotelButton.className = "outlook-hotel";
    hotelButton.textContent = rows[0].hotel_name;
    hotelButton.addEventListener("click", () => openHotelDetail(rows[0].hotel_id, state.outlookStartMonth));
    hotelCell.append(hotelButton); tr.append(hotelCell);

    const freshness = freshnessText(rows);
    const freshnessCell = document.createElement("td");
    const freshnessLabel = document.createElement("span");
    freshnessLabel.className = `forecast-change ${freshness.className}`;
    freshnessLabel.textContent = freshness.text;
    freshnessCell.append(freshnessLabel); tr.append(freshnessCell);

    visibleMonths.forEach((month) => {
      const row = byMonth.get(month);
      const td = document.createElement("td");
      if (!row) { td.textContent = "--"; tr.append(td); return; }
      const button = document.createElement("button");
      const signal = outlookSignal(row);
      button.type = "button"; button.className = `outlook-value ${signal}`;
      if (signal === "no-data") {
        const missing = document.createElement("span");
        missing.textContent = "No budget data";
        button.append(missing);
      } else {
        const revenue = document.createElement("span");
        revenue.textContent = outlookVarianceText(
          "Total rev", row.budget_revenue, row.revenue_variance_percent, row.revenue_variance
        );
        const gop = document.createElement("span");
        gop.textContent = outlookVarianceText(
          "GOP", row.budget_gop, row.gop_variance_percent, row.gop_variance
        );
        button.append(revenue, gop);
      }
      button.addEventListener("click", () => openHotelDetail(row.hotel_id, row.month));
      td.append(button); tr.append(td);
    });
    return tr;
  }));
  el("outlookEmpty").hidden = hotelRows.length > 0;
}

function setupDetailRangeControls() {
  [el("detailFromMonth"), el("detailThroughMonth")].forEach((select) => {
    if (select.options.length) return;
    select.replaceChildren(...Array.from({length: 12}, (_, index) => {
      const option = document.createElement("option");
      option.value = index + 1; option.textContent = monthName(index + 1); return option;
    }));
  });
}

function updateHotelDetailUrl() {
  const url = new URL(window.location.href);
  url.searchParams.set("view", state.view);
  url.searchParams.set("year", String(state.outlookYear));
  if (state.view === "cpor") {
    url.searchParams.set("workspace_hotel_id", String(state.detailHotelId));
  } else {
    url.searchParams.set("hotel_id", String(state.detailHotelId));
    url.searchParams.delete("workspace_hotel_id");
  }
  url.searchParams.set("month", String(state.detailMonth));
  url.searchParams.set("from_month", String(state.detailFromMonth));
  url.searchParams.set("through_month", String(state.detailThroughMonth));
  window.history.replaceState({}, "", url);
}

async function openHotelDetail(hotelId, month, fromMonth = month, throughMonth = month) {
  state.detailHotelId = hotelId;
  state.detailMonth = month;
  state.detailFromMonth = fromMonth;
  state.detailThroughMonth = throughMonth;
  setupDetailRangeControls();
  el("detailFromMonth").value = String(fromMonth);
  el("detailThroughMonth").value = String(throughMonth);
  const hotel = state.hotels.find((candidate) => candidate.hotel_id === hotelId);
  el("detailHotelName").textContent = hotel?.hotel_name || "Hotel workspace";
  el("detailPeriod").textContent = "Loading financial detail.";
  el("detailRangeStatus").textContent = "Loading account detail.";
  updateHotelDetailUrl();
  if (!el("hotelDetailDialog").open) el("hotelDetailDialog").showModal();
  await loadHotelWorkspace();
}

async function loadHotelWorkspace() {
  const version = ++state.detailWorkspaceLoadVersion;
  el("detailRangeStatus").textContent = "Loading account detail.";
  try {
    const response = await api(
      `/api/v1/hotel-workspace?hotel_id=${state.detailHotelId}&year=${state.outlookYear}` +
      `&start_month=${state.detailFromMonth}&end_month=${state.detailThroughMonth}`
    );
    if (version !== state.detailWorkspaceLoadVersion) return;
    state.detailRows = response.data.months;
    state.detailLineItems = response.data.line_items;
    renderHotelDetail();
    renderDetailLineItems();
    const complete = state.detailLineItems.filter((row) =>
      row.current_amount != null && row.budget_amount != null
    ).length;
    const basis = response.data.range.data_basis === "mixed"
      ? "Mixed actual and forecast basis"
      : response.data.range.data_basis === "actual" ? "Certified actual basis" : "Primary forecast basis";
    el("detailRangeStatus").textContent =
      `${monthName(state.detailFromMonth)} through ${monthName(state.detailThroughMonth)} ${state.outlookYear} | ` +
      `${basis} | ${number(complete)} of ${number(state.detailLineItems.length)} accounts complete`;
  } catch (error) {
    if (version !== state.detailWorkspaceLoadVersion) return;
    el("detailPeriod").textContent = error.message;
    el("detailRangeStatus").textContent = error.message;
    state.detailLineItems = [];
    renderDetailLineItems();
  }
}

function selectHotelDetailMonth(month) {
  state.detailMonth = month;
  state.detailFromMonth = month;
  state.detailThroughMonth = month;
  el("detailFromMonth").value = String(month);
  el("detailThroughMonth").value = String(month);
  updateHotelDetailUrl();
  loadHotelWorkspace();
}

function renderHotelDetail() {
  const row = state.detailRows.find((candidate) => candidate.month === state.detailMonth);
  if (!row) { el("detailPeriod").textContent = "No data is available for this month."; return; }
  const basis = row.data_basis === "actual" ? "Actual" : "Forecast";
  el("detailPeriod").textContent = `${monthName(row.month)} ${row.year} | ${basis}`;
  el("detailRevenue").textContent = currency(row.current_revenue);
  el("detailRevenueBudget").textContent = `Budget ${currency(row.budget_revenue)} | ${signedCurrency(row.revenue_variance)}`;
  el("detailGop").textContent = currency(row.current_gop);
  el("detailGopBudget").textContent = `Budget ${currency(row.budget_gop)} | ${signedCurrency(row.gop_variance)}`;
  el("detailMargin").textContent = percent(row.current_gop_margin);
  const marginVariance = row.current_gop_margin == null || row.budget_gop_margin == null
    ? null : Number(row.current_gop_margin) - Number(row.budget_gop_margin);
  el("detailMarginBudget").textContent = marginVariance == null
    ? `Budget ${percent(row.budget_gop_margin)} | Variance --`
    : `Budget ${percent(row.budget_gop_margin)} | ${marginVariance > 0 ? "+" : ""}${number(marginVariance * 100, 1)} pts`;
  el("detailRooms").textContent = number(row.current_occupied_rooms);
  el("detailCpor").textContent = `Rooms CPOR ${money2(row.current_rooms_cpor)} | Budget ${money2(row.budget_rooms_cpor)}`;

  el("detailRevparIndex").textContent = row.revpar_index == null ? "Not loaded" : number(row.revpar_index, 1);
  el("detailRevparChange").textContent = `Index change ${signedSourcePercent(row.revpar_index_change)}`;
  el("detailIntent").textContent = row.intent_to_recommend_score == null ? "Not loaded" : number(row.intent_to_recommend_score, 1);
  el("detailIntentBenchmark").textContent = `Benchmark ${number(row.intent_to_recommend_benchmark, 1)}`;
  el("detailStay").textContent = row.stay_score == null ? "Not loaded" : number(row.stay_score, 1);
  el("detailStayBenchmark").textContent = `Benchmark ${number(row.stay_score_benchmark, 1)}`;

  if (row.data_basis === "actual") el("detailFreshness").textContent = "Accounting-certified actual";
  else if (row.forecast_freshness_status === "confirmation_needed") el("detailFreshness").textContent = "Forecast confirmation needed: no change detected for at least 14 days";
  else if (row.forecast_refresh_required) el("detailFreshness").textContent = `Forecast change detected ${row.forecast_age_days ?? "--"} day(s) ago`;
  else el("detailFreshness").textContent = "Outside the required 90-day forecast window";
  el("detailFreshness").className = `detail-freshness ${row.forecast_freshness_status}`;

  el("detailMonths").replaceChildren(...state.detailRows.map((candidate) => {
    const button = document.createElement("button");
    button.type = "button"; button.textContent = monthName(candidate.month);
    button.setAttribute("aria-pressed", String(candidate.month === state.detailMonth));
    button.className = candidate.data_basis === "actual" ? "actual" : "forecast";
    button.addEventListener("click", () => selectHotelDetailMonth(candidate.month));
    return button;
  }));

  el("detailYearBody").replaceChildren(...state.detailRows.map((candidate) => {
    const tr = document.createElement("tr");
    if (candidate.month === state.detailMonth) tr.className = "selected";
    const values = [monthName(candidate.month), candidate.data_basis === "actual" ? "Actual" : "Forecast",
      currency(candidate.current_revenue), currency(candidate.budget_revenue), signedCurrency(candidate.revenue_variance),
      currency(candidate.current_gop), currency(candidate.budget_gop), signedCurrency(candidate.gop_variance)];
    values.forEach((value, index) => {
      const td = document.createElement("td"); td.textContent = value;
      if ((index === 4 || index === 7) && String(value).startsWith("-")) td.className = "negative";
      if ((index === 4 || index === 7) && String(value).startsWith("+")) td.className = "positive";
      tr.append(td);
    });
    tr.addEventListener("click", () => selectHotelDetailMonth(candidate.month));
    return tr;
  }));
}

function renderDetailLineItems() {
  const term = el("detailLineSearch").value.trim().toLowerCase();
  let rows = state.detailLineItems.filter((row) => {
    const haystack = `${row.description || ""} ${row.account_number || ""} ${row.item_tag || ""}`.toLowerCase();
    return !term || haystack.includes(term);
  });
  if (el("detailLineMode").value === "largest") rows = rows.slice(0, 15);
  el("detailLineBody").replaceChildren(...rows.map((row) => {
    const tr = document.createElement("tr");
    const label = document.createElement("td");
    const stack = document.createElement("span"); stack.className = "detail-line-label";
    const name = document.createElement("strong"); name.textContent = row.description || row.item_tag;
    const identity = document.createElement("small");
    identity.textContent = `Account ${row.account_number || "--"} | ${row.item_tag}`;
    stack.append(name, identity); label.append(stack); tr.append(label);
    [
      currency(row.current_amount), currency(row.budget_amount), signedCurrency(row.variance_to_budget),
      currency(row.prior_year_amount), signedCurrency(row.variance_to_prior_year),
    ].forEach((value) => {
      const td = document.createElement("td"); td.textContent = value; tr.append(td);
    });
    return tr;
  }));
  el("detailLineEmpty").hidden = rows.length > 0;
}

function render() { renderBasis(); renderSummary(); renderTrend(); renderTable(); }

const viewTitles = {
  daily: "Rooms performance",
  outlook: "Hotel outlook",
  pace: "Booking pickup",
  scorecard: "Scorecard",
  cpor: "CPOR Explorer",
  str: "STR market index",
  labor: "Rooms labor",
  data: "Scorecard inputs",
  deepdive: "Deep dive",
};

const DEEP_VIEWS = ["cpor", "labor", "data"];

function setView(view, updateUrl = true) {
  state.view = view;
  const inDeep = DEEP_VIEWS.includes(view);
  if (inDeep) state.lastDeepView = view;
  document.querySelectorAll(".view-tabs [data-view]").forEach((tab) => {
    const active = tab.dataset.view === view || (inDeep && tab.dataset.view === "deepdive");
    tab.setAttribute("aria-selected", String(active));
  });
  const subnav = el("deepdiveSubnav");
  subnav.hidden = !inDeep;
  subnav.querySelectorAll("[data-subview]").forEach((tab) =>
    tab.setAttribute("aria-selected", String(tab.dataset.subview === view)));
  document.title = `${viewTitles[view]} | Wright.BI`;
  const dailySelected = view === "daily";
  const paceSelected = view === "pace";
  const outlookSelected = view === "outlook";
  const cporSelected = view === "cpor";
  const strSelected = view === "str";
  const specialView = dailySelected || paceSelected || outlookSelected || cporSelected || strSelected;
  document.querySelectorAll(".monthly-content").forEach((node) => { node.hidden = specialView; });
  el("dailyPanel").hidden = !dailySelected;
  el("cporPanel").hidden = !cporSelected;
  el("pacePanel").hidden = !paceSelected;
  el("outlookPanel").hidden = !outlookSelected;
  el("strPanel").hidden = !strSelected;
  if (!specialView) syncPeriodBar();
  if (updateUrl) {
    const url = new URL(window.location.href);
    url.searchParams.set("view", view);
    window.history.replaceState({}, "", url);
  }
  if (dailySelected) loadDaily();
  else if (paceSelected) setupPace();
  else if (outlookSelected) setupOutlook();
  else if (cporSelected) setupCpor();
  else if (strSelected) setupStr();
  else loadDashboard();
}

function activateView(button, updateUrl = true) {
  const requested = button.dataset.view;
  if (requested === "deepdive") { setView(state.lastDeepView || "cpor", updateUrl); return; }
  setView(requested, updateUrl);
}

document.querySelectorAll(".view-tabs [data-view]").forEach((button) => button.addEventListener("click", () => activateView(button)));
document.querySelectorAll("#deepdiveSubnav [data-subview]").forEach((button) => button.addEventListener("click", () => setView(button.dataset.subview)));
el("detailCompareCpor").addEventListener("click", () => { el("hotelDetailDialog").close(); setView("cpor"); });
document.querySelectorAll("[data-daily-days]").forEach((button) => button.addEventListener("click", () => {
  state.dailyDays = Number(button.dataset.dailyDays);
  document.querySelectorAll("[data-daily-days]").forEach((candidate) => {
    candidate.setAttribute("aria-pressed", String(candidate === button));
  });
  const url = new URL(window.location.href);
  url.searchParams.set("view", "daily");
  url.searchParams.set("days", String(state.dailyDays));
  window.history.replaceState({}, "", url);
  loadDaily();
}));
function applyScSummaryCollapsed() {
  document.body.classList.toggle("sc-summary-collapsed", state.scSummaryCollapsed);
  const btn = el("scSummaryToggle");
  btn.setAttribute("aria-expanded", String(!state.scSummaryCollapsed));
  btn.textContent = state.scSummaryCollapsed ? "Show summary" : "Hide summary";
}
el("scSummaryToggle").addEventListener("click", () => {
  state.scSummaryCollapsed = !state.scSummaryCollapsed;
  localStorage.setItem("wrightbiScSummary", state.scSummaryCollapsed ? "collapsed" : "open");
  applyScSummaryCollapsed();
});
applyScSummaryCollapsed();
el("scPrev").addEventListener("click", () => stepScPeriod(-1));
el("scNext").addEventListener("click", () => stepScPeriod(1));
document.querySelectorAll("#scModes button").forEach((button) => button.addEventListener("click", () => {
  state.scMode = button.dataset.scmode;
  if (state.scMode === "quarter" && !state.scQuarter) {
    state.scQuarter = Math.floor((state.scMonth - 1) / 3) + 1;
  }
  syncPeriodBar();
  loadDashboard();
}));
document.querySelectorAll("#scQuarters button").forEach((button) => button.addEventListener("click", () => {
  state.scQuarter = Number(button.dataset.scq);
  state.scMode = "quarter";
  syncPeriodBar();
  loadDashboard();
}));
el("scYear").addEventListener("change", () => {
  state.scYear = Number(el("scYear").value);
  syncPeriodBar();
  loadDashboard();
});
el("hotelSelect").addEventListener("change", () => {
  if (state.view === "daily") loadDaily();
  else if (state.view === "pace") loadPace();
  else if (state.view === "outlook") loadOutlook();
  else if (state.view === "cpor") loadCpor();
  else if (state.view === "str") loadStr();
  else loadDashboard();
});
el("refreshButton").addEventListener("click", () => {
  if (state.view === "daily") { state.dailyEnd = null; loadDaily(); }
  else if (state.view === "pace") loadPace();
  else if (state.view === "outlook") loadOutlook();
  else if (state.view === "cpor") loadCpor();
  else if (state.view === "str") loadStr();
  else loadDashboard();
});
el("paceLoadButton").addEventListener("click", loadPace);
el("outlookMonth").addEventListener("change", () => {
  state.outlookStartMonth = Number(el("outlookMonth").value);
  loadOutlook();
});
function syncOutlookUnits() {
  document.querySelectorAll("#outlookUnits button").forEach((button) =>
    button.setAttribute("aria-pressed", String(button.dataset.units === state.outlookMode)));
}
document.querySelectorAll("#outlookUnits button").forEach((button) => button.addEventListener("click", () => {
  state.outlookMode = button.dataset.units;
  localStorage.setItem("wrightbiOutlookMode", state.outlookMode);
  syncOutlookUnits();
  renderOutlook();
}));
syncOutlookUnits();
document.querySelectorAll(".outlook-horizons button").forEach((button) => button.addEventListener("click", () => {
  state.outlookHorizon = button.dataset.horizon;
  document.querySelectorAll(".outlook-horizons button").forEach((candidate) => {
    candidate.setAttribute("aria-pressed", String(candidate === button));
  });
  loadOutlook();
}));
el("cporYear").addEventListener("change", () => {
  state.cporYear = Number(el("cporYear").value);
  state.cporStartMonth = defaultCporMonth(state.cporYear);
  state.cporEndMonth = state.cporStartMonth;
  setupCporControls();
  loadCporCatalog();
});
el("cporStartMonth").addEventListener("change", () => {
  state.cporStartMonth = Number(el("cporStartMonth").value);
  if (state.cporEndMonth < state.cporStartMonth) {
    state.cporEndMonth = state.cporStartMonth; el("cporEndMonth").value = String(state.cporEndMonth);
  }
  loadCpor();
});
el("cporEndMonth").addEventListener("change", () => {
  state.cporEndMonth = Number(el("cporEndMonth").value);
  if (state.cporEndMonth < state.cporStartMonth) {
    state.cporStartMonth = state.cporEndMonth; el("cporStartMonth").value = String(state.cporStartMonth);
  }
  loadCpor();
});
el("cporItemSearch").addEventListener("input", renderCporCatalog);
el("cporAdvancedToggle").addEventListener("click", () => {
  const advanced = el("cporAdvanced");
  const opening = advanced.hidden;
  advanced.hidden = !opening;
  el("cporAdvancedToggle").setAttribute("aria-expanded", String(opening));
  if (opening) { renderCporCatalog(); el("cporItemSearch").focus(); }
});
el("detailRangeLoad").addEventListener("click", () => {
  const fromMonth = Number(el("detailFromMonth").value);
  const throughMonth = Number(el("detailThroughMonth").value);
  if (throughMonth < fromMonth) {
    el("detailRangeStatus").textContent = "Through month must be on or after From month.";
    return;
  }
  state.detailFromMonth = fromMonth;
  state.detailThroughMonth = throughMonth;
  updateHotelDetailUrl();
  loadHotelWorkspace();
});
el("detailLineSearch").addEventListener("input", renderDetailLineItems);
el("detailLineMode").addEventListener("change", renderDetailLineItems);
el("closeHotelDetail").addEventListener("click", () => {
  el("hotelDetailDialog").close();
  if (state.view === "cpor") {
    updateCporUrl();
    return;
  }
  const url = new URL(window.location.href);
  url.searchParams.delete("hotel_id");
  url.searchParams.delete("month");
  url.searchParams.delete("from_month");
  url.searchParams.delete("through_month");
  window.history.replaceState({}, "", url);
});
el("closeDailyDrill").addEventListener("click", () => {
  el("dailyDrillDialog").close();
  const url = new URL(window.location.href);
  url.searchParams.delete("daily_hotel_id");
  url.searchParams.delete("date");
  window.history.replaceState({}, "", url);
});
function shiftDailyDrillMonth(offset) {
  const next = new Date(state.dailyDrillYear, state.dailyDrillMonth - 1 + offset, 1);
  state.dailyDrillYear = next.getFullYear();
  state.dailyDrillMonth = next.getMonth() + 1;
  loadDailyDrill();
}
el("dailyDrillPrevious").addEventListener("click", () => shiftDailyDrillMonth(-1));
el("dailyDrillNext").addEventListener("click", () => shiftDailyDrillMonth(1));

function stepDailyDrillHotel(delta) {
  const order = state.dailyDrillOrder;
  if (order.length <= 1) return;
  const index = order.findIndex((entry) => entry.hotelId === state.dailyDrillHotelId);
  if (index === -1) return;
  const target = order[(index + delta + order.length) % order.length];
  openDailyDrill(target.hotelId, target.date);
}
el("dailyDrillPrevHotel").addEventListener("click", () => stepDailyDrillHotel(-1));
el("dailyDrillNextHotel").addEventListener("click", () => stepDailyDrillHotel(1));
el("dailyDrillHotelSelect").addEventListener("change", (event) => {
  const entry = state.dailyDrillOrder.find((candidate) => String(candidate.hotelId) === event.target.value);
  if (entry) openDailyDrill(entry.hotelId, entry.date);
});
el("dailyDrillDialog").addEventListener("keydown", (event) => {
  if (["INPUT", "SELECT", "TEXTAREA"].includes(event.target.tagName)) return;
  if (event.key === "ArrowRight") { event.preventDefault(); stepDailyDrillHotel(1); }
  else if (event.key === "ArrowLeft") { event.preventDefault(); stepDailyDrillHotel(-1); }
});
const authButton = el("authButton");
if (authButton) authButton.addEventListener("click", () => el("authDialog").showModal());
el("cancelAuth").addEventListener("click", () => el("authDialog").close());
el("authForm").addEventListener("submit", (event) => {
  event.preventDefault(); state.token = el("tokenInput").value.trim();
  localStorage.setItem("wrightbiToken", state.token); sessionStorage.removeItem("wrightbiToken"); el("authDialog").close();
  // Reboot the app so the bootstrap fetches (periods, hotels) that failed
  // before sign-in run again with the token. The URL preserves the view.
  window.location.reload();
});

Promise.all([api("/api/v1/periods"), api("/api/v1/hotels")]).then(([periods, hotels]) => {
  state.periods = periods.data; state.hotels = hotels.data; populateFilters();
  const params = new URLSearchParams(window.location.search);
  const requestedView = params.get("view");
  const allowedViews = ["daily", "scorecard", "str", "outlook", "cpor", "labor", "data", "pace"];
  const initialView = allowedViews.includes(requestedView) ? requestedView : "daily";
  if (initialView === "outlook") {
    const requestedYear = Number(params.get("year"));
    if (Number.isInteger(requestedYear) && state.periods.some((period) => period.year === requestedYear)) {
      state.outlookYear = requestedYear;
    }
  }
  if (initialView === "cpor") {
    const year = Number(params.get("year"));
    const startMonth = Number(params.get("start_month"));
    const endMonth = Number(params.get("end_month"));
    if (Number.isInteger(year) && state.periods.some((period) => period.year === year)) state.cporYear = year;
    if (Number.isInteger(startMonth) && startMonth >= 1 && startMonth <= 12) state.cporStartMonth = startMonth;
    if (Number.isInteger(endMonth) && endMonth >= (state.cporStartMonth || 1) && endMonth <= 12) state.cporEndMonth = endMonth;
    state.cporSelected = params.getAll("item_tag").map((tag) => tag.trim().toUpperCase()).filter(Boolean);
    const hotelId = Number(params.get("hotel_id"));
    if (Number.isInteger(hotelId) && state.hotels.some((hotel) => hotel.hotel_id === hotelId)) {
      el("hotelSelect").value = String(hotelId);
    }
  }
  if (initialView === "daily") {
    const days = Number(params.get("days"));
    if ([1, 7, 30].includes(days)) state.dailyDays = days;
    document.querySelectorAll("[data-daily-days]").forEach((button) => {
      button.setAttribute("aria-pressed", String(Number(button.dataset.dailyDays) === state.dailyDays));
    });
  }
  if (DEEP_VIEWS.includes(initialView)) setView(initialView, false);
  else activateView(document.querySelector(`[data-view="${initialView}"]`), false);
  if (initialView === "outlook") {
    const hotelId = Number(params.get("hotel_id"));
    const month = Number(params.get("month"));
    const fromMonth = Number(params.get("from_month"));
    const throughMonth = Number(params.get("through_month"));
    if (Number.isInteger(hotelId) && hotelId > 0) {
      const selectedMonth = Number.isInteger(month) && month >= 1 && month <= 12
        ? month : state.outlookStartMonth;
      const selectedFrom = Number.isInteger(fromMonth) && fromMonth >= 1 && fromMonth <= 12
        ? fromMonth : selectedMonth;
      const selectedThrough = Number.isInteger(throughMonth) && throughMonth >= selectedFrom && throughMonth <= 12
        ? throughMonth : selectedFrom;
      openHotelDetail(hotelId, selectedMonth, selectedFrom, selectedThrough);
    }
  }
  if (initialView === "cpor") {
    const hotelId = Number(params.get("workspace_hotel_id"));
    const month = Number(params.get("month"));
    const fromMonth = Number(params.get("from_month"));
    const throughMonth = Number(params.get("through_month"));
    if (Number.isInteger(hotelId) && hotelId > 0 && Number.isInteger(month) && month >= 1 && month <= 12) {
      const selectedFrom = Number.isInteger(fromMonth) && fromMonth >= 1 && fromMonth <= 12
        ? fromMonth : month;
      const selectedThrough = Number.isInteger(throughMonth) && throughMonth >= selectedFrom && throughMonth <= 12
        ? throughMonth : selectedFrom;
      state.outlookYear = state.cporYear;
      openHotelDetail(hotelId, month, selectedFrom, selectedThrough);
    }
  }
  if (initialView === "daily") {
    const hotelId = Number(params.get("daily_hotel_id"));
    const dateText = params.get("date");
    if (Number.isInteger(hotelId) && hotelId > 0 && /^\d{4}-\d{2}-\d{2}$/.test(dateText || "")) {
      openDailyDrill(hotelId, dateText);
    }
  }
}).catch((error) => { el("basisText").textContent = error.message; });

// --- STR market view -------------------------------------------------------
const STR_METRIC_LABELS = {
  revpar_index: "RGI", occupancy_index: "MPI", adr_index: "ARI",
  revpar: "RevPAR", occupancy: "Occupancy", adr: "ADR",
};
const STR_GRAIN_LABELS = {week: "Weekly", month: "Monthly", ytd: "Year to date"};
const STR_WINDOW_OPTIONS = {week: [8, 13, 26, 52], month: [6, 12, 24, 36]};
const strPercent = (value) => value == null ? "--" : `${number(value, 1)}%`;
const strIndex = (value) => value == null ? "--" : number(value, 1);
const strChange = (value) => value == null ? "" : `${Number(value) > 0 ? "+" : ""}${number(value, 1)}%`;
const strShortName = (name) => (name || "").split(" - ")[0].trim() || name;
const strMetricValue = (row, metric) => row[metric];
const strMetricFormat = (metric, value) => {
  if (metric === "occupancy") return strPercent(value);
  if (metric === "adr" || metric === "revpar") return money2(value);
  return strIndex(value);
};

function configureStrWindowButtons(selector, grain, selected) {
  const values = STR_WINDOW_OPTIONS[grain] || [];
  document.querySelectorAll(selector).forEach((button, index) => {
    const value = values[index];
    button.hidden = value == null;
    if (value == null) return;
    button.textContent = String(value);
    if (selector === "[data-str-window]") button.dataset.strWindow = String(value);
    else button.dataset.strhWindow = String(value);
    button.setAttribute("aria-pressed", String(value === selected));
  });
}

function strPeriodLabelText(period) {
  if (!period) return "";
  if (period.grain === "week") {
    return `Week of ${longDate(period.period_start)} - ${longDate(period.period_end)}`;
  }
  if (period.grain === "ytd") return `${period.year} through ${longDate(period.period_end)}`;
  return new Intl.DateTimeFormat("en", {month: "long", year: "numeric"})
    .format(parseIsoDate(period.period_start));
}

function strPeriodOptionText(period) {
  if (period.grain === "week") {
    const fmt = new Intl.DateTimeFormat("en", {month: "short", day: "numeric"});
    return `${fmt.format(parseIsoDate(period.period_start))} - ${fmt.format(parseIsoDate(period.period_end))}, ${period.year}`;
  }
  if (period.grain === "ytd") return String(period.year);
  return `${monthName(period.month)} ${period.year}`;
}

function strGrainPeriods() {
  const periods = state.strPeriods.filter((period) => period.grain === state.strGrain);
  if (state.strGrain !== "ytd") return periods;
  const latestByYear = new Map();
  periods.forEach((period) => {
    if (!latestByYear.has(period.year)) latestByYear.set(period.year, period);
  });
  return [...latestByYear.values()];
}

function populateStrPeriods() {
  const periods = strGrainPeriods();
  const select = el("strPeriod");
  el("strPeriodControlLabel").textContent = state.strGrain === "ytd" ? "Year" : "Period";
  select.replaceChildren(...periods.map((period) => {
    const option = document.createElement("option");
    option.value = period.period_end;
    option.textContent = strPeriodOptionText(period);
    return option;
  }));
  if (!periods.some((period) => period.period_end === state.strPeriodEnd)) {
    state.strPeriodEnd = periods.length ? periods[0].period_end : null;
  }
  if (state.strPeriodEnd) select.value = state.strPeriodEnd;
}

async function setupStr() {
  try {
    if (!state.strPeriods.length) {
      const response = await api("/api/v1/market/periods");
      state.strPeriods = response.data;
    }
    configureStrWindowButtons("[data-str-window]", state.strGrain, state.strWindow);
    populateStrPeriods();
    await loadStr();
  } catch (error) {
    el("strStatus").textContent = `STR periods failed to load: ${error.message}`;
  }
}

function setStrCheckResult(message, tone) {
  const box = el("strCheckResult");
  box.hidden = !message;
  box.className = `str-check-result${tone ? " " + tone : ""}`;
  box.textContent = message || "";
}

// The star report lands in a synced folder every Wednesday or Thursday morning.
// This loads whatever is there and not yet audited, then refreshes the view so
// the new week is selectable without a page reload.
async function checkStrUpdates() {
  const button = el("strCheckButton");
  button.disabled = true;
  const original = button.textContent;
  button.textContent = "Checking...";
  setStrCheckResult("Checking the STR folder for new star reports.", "idle");
  try {
    const response = await api("/api/v1/str/refresh", {method: "POST"});
    const summary = response.data;
    // A publish that failed or shipped a partial night still means the star
    // report loaded, so it reads as a warning rather than an outright error.
    const publishTrouble = summary.publish
      && (summary.publish.status !== "published"
        || summary.publish.coverage?.complete === false);
    setStrCheckResult(
      summary.message + (summary.failed.length
        ? " " + summary.failed.map((entry) => `${entry.file}: ${entry.error}`).join("; ")
        : ""),
      summary.failed.length ? "error"
        : (publishTrouble ? "warn" : (summary.loaded.length ? null : "idle")),
    );
    if (summary.loaded.length) {
      state.strPeriods = [];
      state.strPeriodEnd = null;
      await setupStr();
    }
  } catch (error) {
    setStrCheckResult(error.message, "error");
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
}

async function loadStr() {
  const version = ++state.strLoadVersion;
  if (!state.strPeriodEnd) {
    el("strStatus").textContent = "No STR periods are loaded yet.";
    renderStr();
    return;
  }
  el("strStatus").textContent = "Loading STR market data.";
  const hotelId = el("hotelSelect").value;
  const hotelParam = hotelId ? `&hotel_id=${hotelId}` : "";
  const trendGrain = state.strGrain === "ytd" ? "month" : state.strGrain;
  const selectedPeriod = strGrainPeriods().find((period) => period.period_end === state.strPeriodEnd);
  const trendPeriods = state.strGrain === "ytd" ? 60 : state.strWindow;
  try {
    const [market, trend] = await Promise.all([
      api(`/api/v1/market?grain=${state.strGrain}&period_end=${state.strPeriodEnd}${hotelParam}`),
      api(`/api/v1/market/trend?grain=${trendGrain}&periods=${trendPeriods}${hotelParam}`),
    ]);
    if (version !== state.strLoadVersion) return;
    state.strRows = market.data;
    state.strTrend = state.strGrain === "ytd" && selectedPeriod
      ? trend.data.filter((row) => row.year === selectedPeriod.year)
      : trend.data;
    el("strStatus").textContent = `${STR_GRAIN_LABELS[state.strGrain]} STR star report, ${state.strRows.length} properties. Indexes are base 100 = comp set parity.`;
    el("strPeriodLabel").textContent = strPeriodLabelText(selectedPeriod);
    renderStr();
  } catch (error) {
    if (version !== state.strLoadVersion) return;
    el("strStatus").textContent = `STR data failed to load: ${error.message}`;
  }
}

function renderStrCards() {
  const single = Boolean(el("hotelSelect").value);
  document.querySelector(".str-summary").hidden = !single;
  if (!single) return;
  const rows = state.strRows;
  const avg = (key) => rows.length ? rows.reduce((sum, row) => sum + (row[key] ?? 0), 0) / rows.length : null;
  const chg = (key) => rows.length ? rows.reduce((sum, row) => sum + (row[key] ?? 0), 0) / rows.length : null;
  el("strOcc").textContent = strPercent(avg("occupancy"));
  el("strOccChg").textContent = rows.length ? `${strChange(chg("occupancy_change_pct"))} vs last year` : "vs last year";
  el("strAdr").textContent = rows.length ? money2(avg("adr")) : "--";
  el("strAdrChg").textContent = rows.length ? `${strChange(chg("adr_change_pct"))} vs last year` : "vs last year";
  el("strRevpar").textContent = rows.length ? money2(avg("revpar")) : "--";
  el("strRevparChg").textContent = rows.length ? `${strChange(chg("revpar_change_pct"))} vs last year` : "vs last year";
  el("strMpi").textContent = strIndex(avg("occupancy_index"));
  el("strMpiChg").textContent = rows.length ? `${strChange(chg("occupancy_index_change_pct"))} index change` : "index change";
  el("strAri").textContent = strIndex(avg("adr_index"));
  el("strAriChg").textContent = rows.length ? `${strChange(chg("adr_index_change_pct"))} index change` : "index change";
  el("strRgi").textContent = strIndex(avg("revpar_index"));
  const above = rows.filter((row) => (row.revpar_index ?? 0) >= 100).length;
  el("strParity").textContent = rows.length ? `${above} of ${rows.length} at or above parity` : "Above parity --";
}

function strValueCell(value, change, formatter, compValue) {
  const cell = document.createElement("td");
  const wrap = document.createElement("span");
  wrap.className = "str-cell";
  const strong = document.createElement("strong");
  strong.textContent = formatter(value);
  wrap.append(strong);
  if (change != null) {
    const small = document.createElement("small");
    small.className = Number(change) >= 0 ? "up" : "down";
    small.textContent = strChange(change);
    wrap.append(small);
  }
  if (compValue !== undefined) {
    const comp = document.createElement("small");
    comp.className = "cs";
    comp.textContent = `CS ${formatter(compValue)}`;
    wrap.append(comp);
  }
  cell.append(wrap);
  return cell;
}

function strIndexCell(value, change) {
  const cell = strValueCell(value, change, strIndex);
  cell.querySelector(".str-cell").classList.add("str-index");
  if (value != null) {
    cell.querySelector(".str-cell").classList.add(value >= 100 ? "above" : "below");
  }
  return cell;
}

function renderStrTable() {
  const headers = ["Property", "Occupancy", "ADR", "RevPAR", "MPI", "ARI", "RGI", "RGI rank"];
  el("strTableHead").replaceChildren(...headers.map((label) => {
    const th = document.createElement("th");
    th.textContent = label;
    return th;
  }));
  const sortKey = state.strSort;
  const sortFactor = state.strSortDirection === "asc" ? 1 : -1;
  const sorted = [...state.strRows].sort((a, b) => {
    const left = a[sortKey], right = b[sortKey];
    if (left == null && right == null) return 0;
    if (left == null) return 1;
    if (right == null) return -1;
    return sortFactor * (left - right);
  });
  const fragments = [];
  sorted.forEach((row) => {
    const tr = document.createElement("tr");
    tr.className = "str-row";
    const nameCell = document.createElement("td");
    const button = document.createElement("button");
    button.className = "str-property";
    button.type = "button";
    button.textContent = row.hotel_name;
    button.addEventListener("click", () => {
      openStrHotel(row.hotel_id, row.hotel_name, row.period_end, state.strGrain === "week" ? "week" : "month");
    });
    nameCell.append(button);
    tr.append(nameCell);
    // Comp set values render inline under each metric (same stacked-cell
    // pattern as Daily pulse) instead of behind a click-to-expand row.
    tr.append(strValueCell(row.occupancy, row.occupancy_change_pct, strPercent, row.compset_occupancy));
    tr.append(strValueCell(row.adr, row.adr_change_pct, money2, row.compset_adr));
    tr.append(strValueCell(row.revpar, row.revpar_change_pct, money2, row.compset_revpar));
    tr.append(strIndexCell(row.occupancy_index, row.occupancy_index_change_pct));
    tr.append(strIndexCell(row.adr_index, row.adr_index_change_pct));
    tr.append(strIndexCell(row.revpar_index, row.revpar_index_change_pct));
    const rankCell = document.createElement("td");
    const rank = document.createElement("span");
    rank.className = "str-rank";
    if ((row.revpar_rank || "").trim().startsWith("1 ")) rank.classList.add("first");
    rank.textContent = row.revpar_rank || "--";
    rankCell.append(rank);
    tr.append(rankCell);
    fragments.push(tr);
  });
  el("strTableBody").replaceChildren(...fragments);
  el("strEmpty").hidden = sorted.length > 0;
}

function svgNode(tag, attributes = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, value));
  return node;
}

function renderStr() {
  renderStrCards();
  applyStrView();
  if (state.strView === "trends") {
    renderStrMatrix();
  } else {
    renderStrTable();
  }
}

function applyStrView() {
  const ytd = state.strGrain === "ytd";
  if (ytd) state.strView = "snapshot";
  const trends = state.strView === "trends";
  document.querySelector(".str-columns").hidden = trends;
  el("strTrendsWrap").hidden = !trends;
  el("strWindowControls").hidden = !trends || ytd;
  el("strViewControls").hidden = ytd;
  el("strSortLabel").hidden = trends;
  document.querySelectorAll("[data-str-view]").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.strView === state.strView));
  });
}

document.querySelectorAll("[data-str-grain]").forEach((button) => button.addEventListener("click", () => {
  state.strGrain = button.dataset.strGrain;
  document.querySelectorAll("[data-str-grain]").forEach((candidate) => {
    candidate.setAttribute("aria-pressed", String(candidate === button));
  });
  if (state.strGrain === "ytd") state.strView = "snapshot";
  else {
    state.strWindow = state.strWindowByGrain[state.strGrain];
    configureStrWindowButtons("[data-str-window]", state.strGrain, state.strWindow);
  }
  state.strPeriodEnd = null;
  populateStrPeriods();
  loadStr();
}));
el("strPeriod").addEventListener("change", () => {
  state.strPeriodEnd = el("strPeriod").value;
  loadStr();
});
el("strCheckButton").addEventListener("click", checkStrUpdates);
el("strSort").addEventListener("change", () => {
  state.strSort = el("strSort").value;
  if (state.strView !== "trends") renderStrTable();
});
el("strSortDirection").addEventListener("change", () => {
  state.strSortDirection = el("strSortDirection").value;
  if (state.strView === "trends") renderStrMatrix();
  else renderStrTable();
});

// --- STR trends grid --------------------------------------------------------
const STR_TREND_SERIES = [
  ["occupancy_index", "MPI", "#7fb5ae"],
  ["adr_index", "ARI", "#d8a84e"],
  ["revpar_index", "RGI", "#173f49"],
];

function strSlope(values) {
  const points = values.map((value, index) => [index, value]).filter(([, value]) => value != null);
  if (points.length < 3) return null;
  const n = points.length;
  const sumX = points.reduce((s, [x]) => s + x, 0);
  const sumY = points.reduce((s, [, y]) => s + y, 0);
  const sumXY = points.reduce((s, [x, y]) => s + x * y, 0);
  const sumXX = points.reduce((s, [x]) => s + x * x, 0);
  const denominator = n * sumXX - sumX * sumX;
  return denominator ? (n * sumXY - sumX * sumY) / denominator : null;
}

function strTrendFit(values) {
  const points = values.map((value, index) => [index, value]).filter(([, value]) => value != null);
  if (points.length < 3) return values.map(() => null);
  const n = points.length;
  const sumX = points.reduce((sum, [x]) => sum + x, 0);
  const sumY = points.reduce((sum, [, y]) => sum + y, 0);
  const sumXY = points.reduce((sum, [x, y]) => sum + x * y, 0);
  const sumXX = points.reduce((sum, [x]) => sum + x * x, 0);
  const denominator = n * sumXX - sumX * sumX;
  if (!denominator) return values.map(() => null);
  const slope = (n * sumXY - sumX * sumY) / denominator;
  const intercept = (sumY - slope * sumX) / n;
  return values.map((value, index) => value == null ? null : intercept + slope * index);
}

function strTrendTolerance(metric, expected) {
  if (metric.endsWith("_index")) return 1.5;
  if (metric === "occupancy") return 1;
  return Math.max(1.5, Math.abs(expected || 0) * 0.015);
}

function strStreak(values) {
  const clean = values.filter((value) => value != null);
  if (clean.length < 4) return {direction: 0, length: 0};
  let direction = 0, length = 0;
  for (let index = clean.length - 1; index > 0; index -= 1) {
    const step = Math.sign(clean[index] - clean[index - 1]);
    if (!step) break;
    if (!direction) direction = step;
    if (step !== direction) break;
    length += 1;
  }
  return {direction, length};
}

function strTrendUnit() {
  const trendGrain = state.strGrain === "week" ? "week" : "month";
  return trendGrain === "week" ? "wk" : "mo";
}

function strMatrixFormat(metric, value) {
  if (value == null) return "--";
  if (metric === "occupancy") return `${number(value, 1)}%`;
  if (metric === "adr" || metric === "revpar") return `$${number(value, 0)}`;
  return number(value, 1);
}

function renderStrMatrix() {
  const rows = state.strTrend;
  const metric = state.strMatrixMetric;
  const periodsInOrder = [...new Set(rows.map((row) => row.period_end))].sort();
  const byHotel = new Map();
  rows.forEach((row) => {
    if (!byHotel.has(row.hotel_id)) byHotel.set(row.hotel_id, {id: row.hotel_id, name: row.hotel_name, byPeriod: new Map()});
    byHotel.get(row.hotel_id).byPeriod.set(row.period_end, row);
  });
  const hotels = [...byHotel.values()].map((hotel) => {
    const series = periodsInOrder.map((period) => hotel.byPeriod.get(period)?.[metric] ?? null);
    return {...hotel, series, fitted: strTrendFit(series), slope: strSlope(series), streak: strStreak(series)};
  }).sort((a, b) => {
    if (a.slope == null && b.slope == null) return 0;
    if (a.slope == null) return 1;
    if (b.slope == null) return -1;
    return state.strSortDirection === "asc" ? a.slope - b.slope : b.slope - a.slope;
  });

  const unitWord = strTrendUnit() === "wk" ? "weeks" : "months";
  const orderText = state.strSortDirection === "asc" ? "lowest trend first" : "highest trend first";
  el("strTrendsCaption").textContent =
    `${STR_METRIC_LABELS[metric]}, trailing ${periodsInOrder.length} ${unitWord}. Small % is change from the prior ${unitWord.slice(0, -1)}. Red is below that hotel's fitted trend; green is above. ${orderText}.`;

  const fmtHead = new Intl.DateTimeFormat("en", {month: "short", day: "numeric"});
  const headCells = [document.createElement("th")];
  headCells[0].textContent = "Hotel";
  periodsInOrder.forEach((period, index) => {
    const th = document.createElement("th");
    th.textContent = state.strGrain === "week"
      ? fmtHead.format(parseIsoDate(period))
      : new Intl.DateTimeFormat("en", {month: "short", year: "2-digit"}).format(parseIsoDate(period));
    if (index === periodsInOrder.length - 1) th.classList.add("newest");
    headCells.push(th);
  });
  const trendTh = document.createElement("th");
  trendTh.textContent = "Trend";
  headCells.push(trendTh);
  el("strMatrixHead").replaceChildren(...headCells);

  el("strMatrixBody").replaceChildren(...hotels.map((hotel) => {
    const tr = document.createElement("tr");
    const nameCell = document.createElement("td");
    const wrap = document.createElement("span");
    wrap.className = "str-matrix-hotel";
    const button = document.createElement("button");
    button.className = "str-property";
    button.type = "button";
    button.textContent = hotel.name;
    button.addEventListener("click", () => openStrHotel(
      hotel.id, hotel.name, periodsInOrder[periodsInOrder.length - 1],
      state.strGrain === "week" ? "week" : "month",
    ));
    wrap.append(button);
    if (hotel.streak.length >= 3) {
      const flag = document.createElement("span");
      flag.className = `str-streak ${hotel.streak.direction > 0 ? "up" : "down"}`;
      const cadence = state.strGrain === "week" ? "week" : "month";
      flag.textContent = `${hotel.streak.length}-${cadence} ${hotel.streak.direction > 0 ? "increase" : "decline"}`;
      wrap.append(flag);
    }
    nameCell.append(wrap);
    tr.append(nameCell);
    hotel.series.forEach((value, index) => {
      const td = document.createElement("td");
      if (index === hotel.series.length - 1) td.classList.add("newest");
      const cell = document.createElement("span");
      cell.className = "mx-cell";
      if (value == null) cell.classList.add("empty");
      else {
        const expected = hotel.fitted[index];
        const difference = expected == null ? null : value - expected;
        const tolerance = strTrendTolerance(metric, expected);
        if (difference == null || Math.abs(difference) <= tolerance) cell.classList.add("trend-on");
        else cell.classList.add(difference > 0 ? "trend-above" : "trend-below");
        if (difference != null) {
          const direction = difference >= 0 ? "above" : "below";
          cell.title = `${number(Math.abs(difference), 1)} ${direction} this hotel's fitted trend`;
        }
      }
      const valueLine = document.createElement("span");
      valueLine.className = "mx-value";
      valueLine.textContent = strMatrixFormat(metric, value);
      cell.append(valueLine);
      const prior = index > 0 ? hotel.series[index - 1] : null;
      const changePct = value != null && prior != null && prior !== 0 ? (value / prior - 1) * 100 : null;
      const changeLine = document.createElement("small");
      // The cell background says where the value sits against this hotel's
      // fitted trend; the change line carries its own sign, so a green box can
      // hold a red decline. That pairing is what makes a streak flag legible.
      changeLine.className = `mx-change${
        changePct == null ? "" : (changePct >= 0 ? " up" : " down")}`;
      changeLine.textContent = changePct == null ? "" : signedPercent(changePct / 100);
      cell.append(changeLine);
      td.append(cell);
      tr.append(td);
    });
    const trendCell = document.createElement("td");
    const chip = document.createElement("span");
    chip.className = "str-cell";
    const slopeText = document.createElement("small");
    if (hotel.slope != null) {
      slopeText.className = hotel.slope >= 0 ? "up" : "down";
    const arrow = Math.abs(hotel.slope) < 0.05 ? "→" : hotel.slope > 0 ? "↑" : "↓";
      slopeText.textContent = `${arrow} ${number(Math.abs(hotel.slope), 1)}/${strTrendUnit()}`;
    } else {
      slopeText.textContent = "--";
    }
    chip.append(slopeText);
    trendCell.append(chip);
    tr.append(trendCell);
    return tr;
  }));
  el("strTrendsEmpty").hidden = hotels.length > 0;
}

// --- STR hotel drill-down ---------------------------------------------------
function strhSelected() {
  const rows = state.strHotel.data ? state.strHotel.data.market : [];
  if (!rows.length) return null;
  return rows.find((row) => row.period_end === state.strHotel.periodEnd) || rows[rows.length - 1];
}

function strWindowForPeriod(grain, periodEnd, fallback) {
  if (!periodEnd) return fallback;
  const periods = state.strPeriods.filter((period) => period.grain === grain);
  const index = periods.findIndex((period) => period.period_end === periodEnd);
  if (index < 0) return fallback;
  return STR_WINDOW_OPTIONS[grain].find((value) => value >= index + 1) || STR_WINDOW_OPTIONS[grain].at(-1);
}

async function openStrHotel(hotelId, hotelName, periodEnd = null, grain = null) {
  state.strHotel.id = hotelId;
  state.strHotel.name = hotelName;
  state.strHotel.view = "analysis";
  if (grain) state.strHotel.grain = grain;
  state.strHotel.window = strWindowForPeriod(
    state.strHotel.grain, periodEnd, state.strHotel.windowByGrain[state.strHotel.grain],
  );
  state.strHotel.windowByGrain[state.strHotel.grain] = state.strHotel.window;
  state.strHotel.periodEnd = periodEnd;
  state.strHotel.starPeriodEnd = null;
  document.querySelectorAll("[data-strh-grain]").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.strhGrain === state.strHotel.grain));
  });
  configureStrWindowButtons("[data-strh-window]", state.strHotel.grain, state.strHotel.window);
  el("strHotelName").textContent = hotelName;
  el("strHotelDialog").showModal();
  await loadStrHotel();
}

async function loadStrHotel() {
  const version = ++state.strHotel.loadVersion;
  el("strHotelStatus").textContent = "Loading hotel market data.";
  try {
    const response = await api(`/api/v1/market/hotel?hotel_id=${state.strHotel.id}&grain=${state.strHotel.grain}&periods=${state.strHotel.window}`);
    if (version !== state.strHotel.loadVersion) return;
    state.strHotel.data = response.data;
    const count = response.data.market.length;
    const unitWord = state.strHotel.grain === "week" ? "weeks" : "months";
    el("strHotelStatus").textContent = `${count} trailing ${unitWord} loaded. Indexes are base 100 = comp set parity.`;
    renderStrHotel();
  } catch (error) {
    if (version !== state.strHotel.loadVersion) return;
    el("strHotelStatus").textContent = `Hotel market data failed to load: ${error.message}`;
  }
}

function renderStrHotelKpis() {
  const rows = state.strHotel.data ? [...state.strHotel.data.market].reverse() : [];
  if (!rows.some((row) => row.period_end === state.strHotel.periodEnd)) {
    state.strHotel.periodEnd = rows.length ? rows[0].period_end : null;
  }
  const select = el("strHotelPeriod");
  const fmt = new Intl.DateTimeFormat("en", {month: "short", day: "numeric"});
  select.replaceChildren(...rows.map((row) => {
    const option = document.createElement("option");
    option.value = row.period_end;
    option.textContent = state.strHotel.grain === "week"
      ? `${fmt.format(parseIsoDate(row.period_start))} - ${fmt.format(parseIsoDate(row.period_end))}`
      : `${monthName(row.month)} ${row.year}`;
    return option;
  }));
  if (state.strHotel.periodEnd) select.value = state.strHotel.periodEnd;
  const selected = strhSelected();
  el("strHotelPeriodLabel").textContent = selected
    ? (state.strHotel.grain === "week"
        ? `Selected week: ${longDate(selected.period_start)} - ${longDate(selected.period_end)}`
        : `Selected month: ${monthName(selected.month)} ${selected.year}`)
    : "No STR periods loaded.";
  const setIndex = (id, value) => {
    const node = el(id);
    node.textContent = strIndex(value);
    node.classList.remove("above", "below");
    if (value != null) node.classList.add(value >= 100 ? "above" : "below");
  };
  el("strhOcc").textContent = selected ? strPercent(selected.occupancy) : "--";
  el("strhOccCs").textContent = selected ? `Comp set ${strPercent(selected.compset_occupancy)}` : "Comp set --";
  el("strhAdr").textContent = selected ? money2(selected.adr) : "--";
  el("strhAdrCs").textContent = selected ? `Comp set ${money2(selected.compset_adr)}` : "Comp set --";
  el("strhRevpar").textContent = selected ? money2(selected.revpar) : "--";
  el("strhRevparCs").textContent = selected ? `Comp set ${money2(selected.compset_revpar)}` : "Comp set --";
  setIndex("strhMpi", selected ? selected.occupancy_index : null);
  el("strhMpiChg").textContent = selected ? `${strChange(selected.occupancy_index_change_pct)} change` : "Change --";
  setIndex("strhAri", selected ? selected.adr_index : null);
  el("strhAriChg").textContent = selected ? `${strChange(selected.adr_index_change_pct)} change` : "Change --";
  setIndex("strhRgi", selected ? selected.revpar_index : null);
  el("strhRgiRank").textContent = selected && selected.revpar_rank ? `Rank ${selected.revpar_rank}` : "Rank --";
}

function renderStrHotelChart() {
  const wrap = el("strHotelChart");
  const rows = state.strHotel.data ? state.strHotel.data.market : [];
  const metric = state.strHotel.metric;
  if (rows.length < 2) { wrap.replaceChildren(); el("strHotelChartNote").textContent = "Not enough periods for a line."; return; }
  const isIndex = metric.endsWith("_index");
  const compKey = {occupancy: "compset_occupancy", adr: "compset_adr", revpar: "compset_revpar"}[metric];
  const width = 940, height = 210, left = 46, bottom = 22, top = 10;
  const plotWidth = width - left - 10, plotHeight = height - top - bottom;
  let values = rows.map((row) => row[metric]).filter((v) => v != null);
  if (compKey) values = values.concat(rows.map((row) => row[compKey]).filter((v) => v != null));
  if (isIndex) values = values.concat([92, 108]);
  const min = Math.min(...values) * 0.97, max = Math.max(...values) * 1.03;
  const xFor = (index) => left + (index / (rows.length - 1)) * plotWidth;
  const yFor = (value) => top + plotHeight - ((value - min) / (max - min || 1)) * plotHeight;
  const svg = svgNode("svg", {viewBox: `0 0 ${width} ${height}`});
  const formatTick = (value) => metric === "occupancy" ? `${number(value, 0)}%` : (metric === "adr" || metric === "revpar") ? `$${number(value, 0)}` : number(value, 0);
  [min, (min + max) / 2, max].forEach((tick) => {
    const y = yFor(tick);
    svg.append(svgNode("line", {x1: left, x2: width - 10, y1: y, y2: y, class: "chart-grid"}));
    const label = svgNode("text", {x: left - 5, y: y + 3, "text-anchor": "end", class: "chart-label"});
    label.textContent = formatTick(tick);
    svg.append(label);
  });
  if (isIndex && 100 >= min && 100 <= max) {
    const parityY = yFor(100);
    svg.append(svgNode("line", {x1: left, x2: width - 10, y1: parityY, y2: parityY, class: "str-parity-line"}));
  }
  const lineFor = (points, className) => svgNode("path", {
    d: points.map((point, index) => `${index === 0 ? "M" : "L"}${point[0].toFixed(1)},${point[1].toFixed(1)}`).join(" "),
    class: className,
  });
  if (compKey) {
    const compPoints = rows.map((row, index) => row[compKey] == null ? null : [xFor(index), yFor(row[compKey])]).filter(Boolean);
    if (compPoints.length > 1) svg.append(lineFor(compPoints, "str-trend-line compset"));
  }
  const points = rows.map((row, index) => row[metric] == null ? null : [xFor(index), yFor(row[metric])]).filter(Boolean);
  if (points.length > 1) svg.append(lineFor(points, "str-trend-line focus"));
  const labelEvery = rows.length <= 13 ? 1 : rows.length <= 26 ? 2 : 4;
  rows.forEach((row, index) => {
    const value = row[metric];
    if (value == null || (index % labelEvery !== 0 && index !== rows.length - 1)) return;
    const x = xFor(index), y = yFor(value);
    svg.append(svgNode("circle", {cx: x, cy: y, r: 2.6, class: "str-point-marker"}));
    const label = svgNode("text", {
      x, y: y < top + 14 ? y + 13 : y - 7,
      "text-anchor": "middle", class: "str-point-value",
    });
    label.textContent = metric === "occupancy"
      ? `${number(value, 1)}%`
      : (metric === "adr" || metric === "revpar") ? `$${number(value, 0)}` : number(value, 1);
    svg.append(label);
  });
  rows.forEach((row, index) => {
    if (index % Math.ceil(rows.length / 8) !== 0 && index !== rows.length - 1) return;
    const label = svgNode("text", {x: xFor(index), y: height - 6, "text-anchor": "middle", class: "chart-label"});
    label.textContent = new Intl.DateTimeFormat("en", {month: "short", day: "numeric"}).format(parseIsoDate(row.period_end));
    svg.append(label);
  });
  const rangeWord = state.strHotel.grain === "week" ? "weeks" : "months";
  const rangeNote = `Trailing ${rows.length} ${rangeWord}. `;
  el("strHotelChartNote").textContent = compKey
    ? `${rangeNote}${STR_METRIC_LABELS[metric]}: property (solid teal) vs comp set (dashed gold)`
    : `${rangeNote}${STR_METRIC_LABELS[metric]} vs the dashed parity line`;
  wrap.replaceChildren(svg);
}

function renderStrHotelMarketTable() {
  const rows = state.strHotel.data ? [...state.strHotel.data.market].reverse() : [];
  const headers = ["Period", "Occ", "CS Occ", "MPI", "ADR", "CS ADR", "ARI", "RevPAR", "CS RevPAR", "RGI", "RGI rank"];
  el("strHotelTableHead").replaceChildren(...headers.map((label, index) => {
    const th = document.createElement("th");
    th.textContent = label;
    if ([1, 4, 7].includes(index)) th.classList.add("group");
    return th;
  }));
  const fmt = new Intl.DateTimeFormat("en", {month: "short", day: "numeric"});
  el("strHotelTableBody").replaceChildren(...rows.map((row) => {
    const tr = document.createElement("tr");
    const period = document.createElement("td");
    period.textContent = state.strHotel.grain === "week"
      ? `${fmt.format(parseIsoDate(row.period_start))} - ${fmt.format(parseIsoDate(row.period_end))}`
      : `${monthName(row.month)} ${row.year}`;
    tr.append(period);
    const cells = [
      [strPercent(row.occupancy), true], [strPercent(row.compset_occupancy)], [strIndex(row.occupancy_index), false, row.occupancy_index],
      [money2(row.adr), true], [money2(row.compset_adr)], [strIndex(row.adr_index), false, row.adr_index],
      [money2(row.revpar), true], [money2(row.compset_revpar)], [strIndex(row.revpar_index), false, row.revpar_index],
      [row.revpar_rank || "--"],
    ];
    cells.forEach(([text, group, indexValue]) => {
      const td = document.createElement("td");
      if (group) td.classList.add("group");
      if (indexValue != null) {
        const cell = document.createElement("span");
        cell.className = `mx-cell ${indexValue >= 100 ? "above" : "below"}`;
        cell.textContent = text;
        td.append(cell);
      } else {
        td.textContent = text;
      }
      tr.append(td);
    });
    return tr;
  }));
}

function renderStrHotelRevenue() {
  const data = state.strHotel.data;
  const revenue = data ? [...data.revenue].reverse() : [];
  const headers = ["Period", "Actual", "Budget", "Var to budget", "Forecast", "Var to forecast", "Coverage"];
  el("strHotelRevHead").replaceChildren(...headers.map((label) => {
    const th = document.createElement("th");
    th.textContent = label;
    return th;
  }));
  const fmt = new Intl.DateTimeFormat("en", {month: "short", day: "numeric"});
  const varCell = (actual, comparison) => {
    const td = document.createElement("td");
    if (actual == null || comparison == null) { td.textContent = "--"; return td; }
    const diff = actual - comparison;
    const span = document.createElement("span");
    span.className = `rev-var ${diff >= 0 ? "up" : "down"}`;
    span.textContent = signedCurrency(diff);
    td.append(span);
    return td;
  };
  el("strHotelRevBody").replaceChildren(...revenue.map((row) => {
    const tr = document.createElement("tr");
    const period = document.createElement("td");
    period.textContent = state.strHotel.grain === "week"
      ? `${fmt.format(parseIsoDate(row.period_start))} - ${fmt.format(parseIsoDate(row.period_end))}`
      : new Intl.DateTimeFormat("en", {month: "long", year: "numeric"}).format(parseIsoDate(row.period_start));
    tr.append(period);
    const actual = document.createElement("td");
    actual.textContent = row.actual_rooms_revenue != null ? currency(row.actual_rooms_revenue) : "--";
    tr.append(actual);
    const budget = document.createElement("td");
    budget.textContent = row.budget_rooms_revenue != null ? currency(row.budget_rooms_revenue) : "--";
    tr.append(budget);
    tr.append(varCell(row.actual_rooms_revenue, row.budget_rooms_revenue));
    const forecast = document.createElement("td");
    forecast.textContent = row.forecast_rooms_revenue != null ? currency(row.forecast_rooms_revenue) : "--";
    tr.append(forecast);
    tr.append(varCell(row.actual_rooms_revenue, row.forecast_rooms_revenue));
    const coverage = document.createElement("td");
    const days = row.actual_days_with_data ?? 0;
    coverage.textContent = `${days} of ${row.period_days} days`;
    if (days < row.period_days) {
      const flag = document.createElement("span");
      flag.className = "rev-partial";
      flag.textContent = "partial";
      coverage.append(flag);
    }
    tr.append(coverage);
    return tr;
  }));
  el("strHotelRevEmpty").hidden = revenue.length > 0;
}

function renderStrHotelReport() {
  const rows = state.strHotel.data ? [...state.strHotel.data.market].reverse() : [];
  const select = el("strStarPeriod");
  const periodFmt = new Intl.DateTimeFormat("en", {month: "short", day: "numeric"});
  if (!rows.some((row) => row.period_end === state.strHotel.starPeriodEnd)) {
    state.strHotel.starPeriodEnd = rows.length ? rows[0].period_end : null;
  }
  select.replaceChildren(...rows.map((row) => {
    const option = document.createElement("option");
    option.value = row.period_end;
    option.textContent = `${periodFmt.format(parseIsoDate(row.period_start))} - ${periodFmt.format(parseIsoDate(row.period_end))}`;
    return option;
  }));
  if (state.strHotel.starPeriodEnd) select.value = state.strHotel.starPeriodEnd;
  const row = rows.find((entry) => entry.period_end === state.strHotel.starPeriodEnd);
  el("strStarDate").textContent = row
    ? `${longDate(row.period_start)} - ${longDate(row.period_end)}`
    : "No weekly STAR data loaded";

  const metrics = [
    {label: "Occupancy", index: "MPI", format: strPercent, value: "occupancy", comp: "compset_occupancy", indexValue: "occupancy_index", change: "occupancy_change_pct", compChange: "compset_occupancy_change_pct", indexChange: "occupancy_index_change_pct", rank: "occupancy_rank"},
    {label: "ADR", index: "ARI", format: money2, value: "adr", comp: "compset_adr", indexValue: "adr_index", change: "adr_change_pct", compChange: "compset_adr_change_pct", indexChange: "adr_index_change_pct", rank: "adr_rank"},
    {label: "RevPAR", index: "RGI", format: money2, value: "revpar", comp: "compset_revpar", indexValue: "revpar_index", change: "revpar_change_pct", compChange: "compset_revpar_change_pct", indexChange: "revpar_index_change_pct", rank: "revpar_rank"},
  ];
  const bodyRows = [];
  if (row) metrics.forEach((metric) => {
    const section = document.createElement("tr");
    section.className = "str-star-metric";
    const heading = document.createElement("th");
    heading.colSpan = 5;
    heading.textContent = metric.label;
    section.append(heading);
    bodyRows.push(section);
    [
      ["My Property", metric.format(row[metric.value]), row[metric.change], null],
      ["Comp Set", metric.format(row[metric.comp]), row[metric.compChange], null],
      [`Index (${metric.index})`, strIndex(row[metric.indexValue]), row[metric.indexChange], row[metric.rank]],
    ].forEach(([label, value, change, rank]) => {
      const tr = document.createElement("tr");
      const name = document.createElement("th");
      name.colSpan = 2;
      name.scope = "row";
      name.textContent = label;
      const total = document.createElement("td");
      total.textContent = value;
      const changeCell = document.createElement("td");
      const changeBadge = document.createElement("span");
      changeBadge.className = `str-star-change ${change == null ? "flat" : change > 0 ? "up" : change < 0 ? "down" : "flat"}`;
      changeBadge.textContent = change == null ? "--" : strChange(change);
      changeCell.append(changeBadge);
      const rankCell = document.createElement("td");
      rankCell.textContent = rank || "--";
      tr.append(name, total, changeCell, rankCell);
      bodyRows.push(tr);
    });
  });
  el("strStarBody").replaceChildren(...bodyRows);
}

function applyStrHotelView() {
  const report = state.strHotel.view === "report";
  el("strHotelAnalysis").hidden = report;
  el("strHotelReport").hidden = !report;
  document.querySelectorAll("[data-strh-analysis-control]").forEach((control) => { control.hidden = report; });
  document.querySelectorAll("[data-strh-view]").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.strhView === state.strHotel.view));
  });
}

function renderStrHotel() {
  applyStrHotelView();
  renderStrHotelKpis();
  renderStrHotelChart();
  renderStrHotelMarketTable();
  renderStrHotelRevenue();
  renderStrHotelReport();
}

el("closeStrHotel").addEventListener("click", () => el("strHotelDialog").close());
el("strHotelMetric").addEventListener("change", () => {
  state.strHotel.metric = el("strHotelMetric").value;
  renderStrHotelChart();
});
el("strHotelPeriod").addEventListener("change", () => {
  state.strHotel.periodEnd = el("strHotelPeriod").value;
  renderStrHotelKpis();
});
el("strStarPeriod").addEventListener("change", () => {
  state.strHotel.starPeriodEnd = el("strStarPeriod").value;
  renderStrHotelReport();
});
document.querySelectorAll("[data-strh-view]").forEach((button) => button.addEventListener("click", () => {
  state.strHotel.view = button.dataset.strhView;
  if (state.strHotel.view === "report" && state.strHotel.grain !== "week") {
    state.strHotel.grain = "week";
    state.strHotel.window = state.strHotel.windowByGrain.week;
    state.strHotel.periodEnd = null;
    state.strHotel.starPeriodEnd = null;
    document.querySelectorAll("[data-strh-grain]").forEach((grainButton) => {
      grainButton.setAttribute("aria-pressed", String(grainButton.dataset.strhGrain === "week"));
    });
    configureStrWindowButtons("[data-strh-window]", "week", state.strHotel.window);
    loadStrHotel();
    return;
  }
  applyStrHotelView();
  if (state.strHotel.view === "report") renderStrHotelReport();
}));
document.querySelectorAll("[data-strh-grain]").forEach((button) => button.addEventListener("click", () => {
  state.strHotel.grain = button.dataset.strhGrain;
  state.strHotel.window = state.strHotel.windowByGrain[state.strHotel.grain];
  state.strHotel.periodEnd = null;
  document.querySelectorAll("[data-strh-grain]").forEach((candidate) => {
    candidate.setAttribute("aria-pressed", String(candidate === button));
  });
  configureStrWindowButtons("[data-strh-window]", state.strHotel.grain, state.strHotel.window);
  loadStrHotel();
}));
document.querySelectorAll("[data-strh-window]").forEach((button) => button.addEventListener("click", () => {
  state.strHotel.window = Number(button.dataset.strhWindow);
  state.strHotel.windowByGrain[state.strHotel.grain] = state.strHotel.window;
  document.querySelectorAll("[data-strh-window]").forEach((candidate) => {
    candidate.setAttribute("aria-pressed", String(candidate === button));
  });
  loadStrHotel();
}));
el("strMatrixMetric").addEventListener("change", () => {
  state.strMatrixMetric = el("strMatrixMetric").value;
  renderStrMatrix();
});

document.querySelectorAll("[data-str-view]").forEach((button) => button.addEventListener("click", () => {
  if (state.strGrain === "ytd") return;
  state.strView = button.dataset.strView;
  renderStr();
}));
document.querySelectorAll("[data-str-window]").forEach((button) => button.addEventListener("click", () => {
  state.strWindow = Number(button.dataset.strWindow);
  state.strWindowByGrain[state.strGrain] = state.strWindow;
  document.querySelectorAll("[data-str-window]").forEach((candidate) => {
    candidate.setAttribute("aria-pressed", String(candidate === button));
  });
  loadStr();
}));
