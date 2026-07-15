const state = {
  periods: [], hotels: [], rows: [], history: [], view: "scorecard",
  exceptionsOnly: false, token: sessionStorage.getItem("wrightbiToken") || "",
  loadVersion: 0, paceSnapshots: [], paceRows: [],
  outlookRows: [], outlookHorizon: "month", outlookStartMonth: null,
  outlookYear: null, detailRows: [], detailHotelId: null, detailMonth: null,
};

const el = (id) => document.getElementById(id);
const monthName = (month) => new Intl.DateTimeFormat("en", {month: "short"}).format(new Date(2020, month - 1, 1));
const number = (value, digits = 0) => value == null ? "--" : Number(value).toLocaleString("en-US", {maximumFractionDigits: digits, minimumFractionDigits: digits});
const currency = (value) => value == null ? "--" : Number(value).toLocaleString("en-US", {style: "currency", currency: "USD", maximumFractionDigits: 0});
const percent = (value) => value == null ? "--" : Number(value).toLocaleString("en-US", {style: "percent", maximumFractionDigits: 1});
const money2 = (value) => value == null ? "--" : Number(value).toLocaleString("en-US", {style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2});
const signedNumber = (value) => value == null ? "--" : `${Number(value) > 0 ? "+" : ""}${number(value)}`;
const signedCurrency = (value) => value == null ? "--" : `${Number(value) > 0 ? "+" : ""}${currency(value)}`;
const signedPercent = (value) => value == null ? "--" : `${Number(value) > 0 ? "+" : ""}${percent(value)}`;
const outlookVarianceText = (label, budget, variancePercent, varianceDollars) => {
  const usePercent = Number(budget) > 0 && variancePercent != null;
  return `${label} ${usePercent ? signedPercent(variancePercent) : signedCurrency(varianceDollars)}`;
};
const average = (rows, key) => {
  const values = rows.map((row) => Number(row[key])).filter(Number.isFinite);
  return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
};

async function api(path) {
  const headers = state.token ? {Authorization: `Bearer ${state.token}`} : {};
  const response = await fetch(path, {headers});
  if (response.status === 401) {
    el("authDialog").showModal();
    throw new Error("API authorization is required.");
  }
  if (!response.ok) throw new Error(`Request failed with status ${response.status}.`);
  return response.json();
}

function setBusy(message) {
  el("basisPill").textContent = "Loading";
  el("basisText").textContent = message;
  el("tableBody").replaceChildren();
  el("emptyState").hidden = false;
  el("emptyState").textContent = message;
}

function selectedPeriod() {
  const [year, month] = el("periodSelect").value.split("-").map(Number);
  return state.periods.find((period) => period.year === year && period.month === month);
}

function populateFilters() {
  const periodSelect = el("periodSelect");
  state.periods.forEach((period) => {
    const option = document.createElement("option");
    option.value = `${period.year}-${period.month}`;
    option.textContent = `${monthName(period.month)} ${period.year} | ${period.data_basis === "actual" ? "Actual" : "Forecast"}`;
    periodSelect.append(option);
  });
  const hotelSelect = el("hotelSelect");
  state.hotels.forEach((hotel) => {
    const option = document.createElement("option");
    option.value = hotel.hotel_id;
    option.textContent = hotel.hotel_name;
    hotelSelect.append(option);
  });
}

async function loadDashboard() {
  const version = ++state.loadVersion;
  const period = selectedPeriod();
  if (!period) return;
  const hotelId = el("hotelSelect").value;
  const hotelQuery = hotelId ? `&hotel_id=${encodeURIComponent(hotelId)}` : "";
  setBusy("Loading scorecard data.");
  try {
    const scorecard = await api(`/api/v1/scorecard?year=${period.year}&month=${period.month}${hotelQuery}`);
    if (version !== state.loadVersion) return;
    state.rows = scorecard.data;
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
    const history = await api(`/api/v1/scorecard/history?year=${period.year}${hotelQuery}`);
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
  const period = selectedPeriod();
  const actual = period?.data_basis === "actual";
  el("basisBanner").classList.toggle("open", !actual);
  el("basisPill").textContent = actual ? "Certified actual" : "Open forecast";
  const note = period?.status_note ? ` Note: ${period.status_note}.` : "";
  el("basisText").textContent = actual
    ? `${monthName(period.month)} ${period.year} is accounting-certified. All current measures use actual.${note}`
    : `${monthName(period.month)} ${period.year} is open. All current measures use the primary forecast.${note}`;
  el("revenueBasis").textContent = actual ? "Certified actual basis" : "Primary forecast basis";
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
    ["Actual revenue", "actual_revenue", "currency"], ["Budget revenue", "budget_revenue", "currency"],
    ["Forecast revenue", "forecast_revenue", "currency"], ["Current GOP", "current_gop", "currency"],
    ["Budget GOP", "budget_gop", "currency"], ["Occupied rooms", "current_occupied_rooms", "number"],
    ["Basis", "data_basis", "basis"],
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
  else if (type === "basis") cell.textContent = value === "actual" ? "Actual" : "Forecast";
  else cell.textContent = value ?? "--";
  if ((type === "money2" || type === "currency") && Number(value) < 0) cell.classList.add("negative");
}

function renderTable() {
  const config = columns[state.view];
  el("tableTitle").textContent = state.view === "labor" ? "Rooms labor" : state.view === "cpor" ? "CPOR" : state.view === "data" ? "Source data" : "Scorecard";
  el("exceptionsButton").hidden = state.view !== "scorecard";
  const exceptions = state.rows.filter((row) => Number(row.financial_score) < Number(row.financial_score_possible));
  el("exceptionCount").textContent = `(${exceptions.length})`;
  let rows = state.exceptionsOnly && state.view === "scorecard" ? exceptions : [...state.rows];
  rows.sort(state.view === "scorecard"
    ? (a, b) => Number(a.financial_score) - Number(b.financial_score) || a.hotel_name.localeCompare(b.hotel_name)
    : (a, b) => a.hotel_name.localeCompare(b.hotel_name));

  const head = el("tableHead");
  head.replaceChildren(...config.map(([label]) => {
    const th = document.createElement("th"); th.scope = "col"; th.textContent = label; return th;
  }));
  const body = el("tableBody");
  body.replaceChildren(...rows.map((row) => {
    const tr = document.createElement("tr");
    config.forEach(([, key, type]) => {
      const td = document.createElement("td"); cellContent(td, row[key], type); tr.append(td);
    });
    return tr;
  }));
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
    state.outlookYear = state.periods.some((period) => period.year === currentYear)
      ? currentYear : Math.max(...state.periods.map((period) => period.year));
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
      "Forecasts for the current month and next two months are expected every Thursday. " +
      "A confirmation warning appears after 14 days without a detected change.";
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

function freshnessText(rows) {
  const required = rows.filter((row) => row.forecast_refresh_required);
  if (!required.length) return {text: "Not in 90-day window", className: "quiet"};
  if (required.some((row) => row.forecast_freshness_status === "confirmation_needed")) {
    return {text: "Confirmation needed", className: "stale"};
  }
  if (required.some((row) => row.forecast_freshness_status === "unknown")) {
    return {text: "No change baseline", className: "stale"};
  }
  const latest = required.map((row) => row.forecast_last_changed_at).filter(Boolean).sort().at(-1);
  return {text: latest ? `Changed ${new Date(latest).toLocaleDateString("en-US", {month: "short", day: "numeric"})}` : "Current", className: "current"};
}

function renderOutlook() {
  const {start, end} = outlookRange();
  const visibleMonths = Array.from({length: end - start + 1}, (_, index) => start + index);
  const head = ["Property", "Forecast change", ...visibleMonths.map(monthName)];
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
          "Rev", row.budget_revenue, row.revenue_variance_percent, row.revenue_variance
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

async function openHotelDetail(hotelId, month) {
  state.detailHotelId = hotelId;
  state.detailMonth = month;
  const hotel = state.hotels.find((candidate) => candidate.hotel_id === hotelId);
  el("detailHotelName").textContent = hotel?.hotel_name || "Hotel detail";
  el("detailPeriod").textContent = "Loading financial detail.";
  const url = new URL(window.location.href);
  url.searchParams.set("view", "outlook");
  url.searchParams.set("hotel_id", String(hotelId));
  url.searchParams.set("month", String(month));
  window.history.replaceState({}, "", url);
  if (!el("hotelDetailDialog").open) el("hotelDetailDialog").showModal();
  try {
    const response = await api(
      `/api/v1/outlook?year=${state.outlookYear}&start_month=1&end_month=12&hotel_id=${hotelId}`
    );
    state.detailRows = response.data;
    renderHotelDetail();
  } catch (error) {
    el("detailPeriod").textContent = error.message;
  }
}

function renderHotelDetail() {
  const row = state.detailRows.find((candidate) => candidate.month === state.detailMonth);
  if (!row) { el("detailPeriod").textContent = "No data is available for this month."; return; }
  const basis = row.data_basis === "actual" ? "Actual" : "Forecast";
  const url = new URL(window.location.href);
  url.searchParams.set("month", String(row.month));
  window.history.replaceState({}, "", url);
  el("detailPeriod").textContent = `${monthName(row.month)} ${row.year} · ${basis}`;
  el("detailRevenue").textContent = currency(row.current_revenue);
  el("detailRevenueBudget").textContent = `Budget ${currency(row.budget_revenue)} · ${signedCurrency(row.revenue_variance)}`;
  el("detailGop").textContent = currency(row.current_gop);
  el("detailGopBudget").textContent = `Budget ${currency(row.budget_gop)} · ${signedCurrency(row.gop_variance)}`;
  el("detailMargin").textContent = percent(row.current_gop_margin);
  const marginVariance = Number(row.current_gop_margin) - Number(row.budget_gop_margin);
  el("detailMarginBudget").textContent = `Budget ${percent(row.budget_gop_margin)} · ${marginVariance > 0 ? "+" : ""}${number(marginVariance * 100, 1)} pts`;
  el("detailRooms").textContent = number(row.current_occupied_rooms);
  el("detailCpor").textContent = `Rooms CPOR ${money2(row.current_rooms_cpor)} · Budget ${money2(row.budget_rooms_cpor)}`;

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
    button.addEventListener("click", () => { state.detailMonth = candidate.month; renderHotelDetail(); });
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
    tr.addEventListener("click", () => { state.detailMonth = candidate.month; renderHotelDetail(); });
    return tr;
  }));
}

function render() { renderBasis(); renderSummary(); renderTrend(); renderTable(); }

document.querySelectorAll("[data-view]").forEach((button) => button.addEventListener("click", () => {
  state.view = button.dataset.view;
  state.exceptionsOnly = false;
  el("exceptionsButton").setAttribute("aria-pressed", "false");
  document.querySelectorAll("[data-view]").forEach((tab) => tab.setAttribute("aria-selected", String(tab === button)));
  const paceSelected = state.view === "pace";
  const outlookSelected = state.view === "outlook";
  const specialView = paceSelected || outlookSelected;
  document.querySelectorAll(".monthly-content").forEach((node) => { node.hidden = specialView; });
  el("pacePanel").hidden = !paceSelected;
  el("outlookPanel").hidden = !outlookSelected;
  el("periodFilter").hidden = specialView;
  if (paceSelected) setupPace();
  else if (outlookSelected) setupOutlook();
  else renderTable();
}));
el("exceptionsButton").addEventListener("click", () => {
  state.exceptionsOnly = !state.exceptionsOnly;
  el("exceptionsButton").setAttribute("aria-pressed", String(state.exceptionsOnly));
  renderTable();
});
el("periodSelect").addEventListener("change", loadDashboard);
el("hotelSelect").addEventListener("change", () => {
  if (state.view === "pace") loadPace();
  else if (state.view === "outlook") loadOutlook();
  else loadDashboard();
});
el("refreshButton").addEventListener("click", () => {
  if (state.view === "pace") loadPace();
  else if (state.view === "outlook") loadOutlook();
  else loadDashboard();
});
el("paceLoadButton").addEventListener("click", loadPace);
el("outlookMonth").addEventListener("change", () => {
  state.outlookStartMonth = Number(el("outlookMonth").value);
  loadOutlook();
});
document.querySelectorAll(".outlook-horizons button").forEach((button) => button.addEventListener("click", () => {
  state.outlookHorizon = button.dataset.horizon;
  document.querySelectorAll(".outlook-horizons button").forEach((candidate) => {
    candidate.setAttribute("aria-pressed", String(candidate === button));
  });
  loadOutlook();
}));
el("closeHotelDetail").addEventListener("click", () => {
  el("hotelDetailDialog").close();
  const url = new URL(window.location.href);
  url.searchParams.delete("hotel_id");
  url.searchParams.delete("month");
  window.history.replaceState({}, "", url);
});
const authButton = el("authButton");
if (authButton) authButton.addEventListener("click", () => el("authDialog").showModal());
el("cancelAuth").addEventListener("click", () => el("authDialog").close());
el("authForm").addEventListener("submit", (event) => {
  event.preventDefault(); state.token = el("tokenInput").value.trim();
  sessionStorage.setItem("wrightbiToken", state.token); el("authDialog").close();
  if (state.view === "pace") setupPace();
  else if (state.view === "outlook") loadOutlook();
  else loadDashboard();
});

Promise.all([api("/api/v1/periods"), api("/api/v1/hotels")]).then(([periods, hotels]) => {
  state.periods = periods.data; state.hotels = hotels.data; populateFilters();
  const params = new URLSearchParams(window.location.search);
  const requestedView = params.get("view");
  if (["pace", "outlook"].includes(requestedView)) {
    document.querySelector(`[data-view="${requestedView}"]`).click();
    const hotelId = Number(params.get("hotel_id"));
    const month = Number(params.get("month"));
    if (requestedView === "outlook" && Number.isInteger(hotelId) && hotelId > 0) {
      openHotelDetail(hotelId, Number.isInteger(month) && month >= 1 && month <= 12 ? month : state.outlookStartMonth);
    }
  } else {
    loadDashboard();
  }
}).catch((error) => { el("basisText").textContent = error.message; });
