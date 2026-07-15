"use strict";

const views = ["outlook", "risk", "cpor"];
const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
let selectedHorizon = "month";
let selectedStartMonth = 7;
let selectedDrawerHotel = null;
let selectedDrawerMonth = 7;

function getHorizon(name = selectedHorizon) {
  if (name === "month") return { label: months[selectedStartMonth], months: [selectedStartMonth] };
  if (name === "3m") {
    const monthIndexes = months.map((_, index) => index).slice(selectedStartMonth, selectedStartMonth + 3);
    return { label: `${months[monthIndexes[0]]} through ${months[monthIndexes.length - 1]}`, months: monthIndexes };
  }
  if (name === "roy") return { label: `${months[selectedStartMonth]} through December`, months: months.map((_, index) => index).slice(selectedStartMonth) };
  return { label: "January through December", months: months.map((_, index) => index) };
}

const outlookHotels = [
  { code: "PPK", name: "Four Points by Sheraton Memphis East", updated: "Jun 28", days: 16, revenue: -5.8, gop: -9.1, phase: 0 },
  { code: "LKP", name: "Grand Adirondack Hotel", updated: "Jul 5", days: 9, revenue: -4.2, gop: -7.0, phase: 2 },
  { code: "HMB", name: "Hampton Inn Myrtle Beach Northwood", updated: "Jul 12", days: 2, revenue: -1.3, gop: -2.8, phase: 1 },
  { code: "JHW", name: "Hampton Inn Jackson Hole", updated: "Jul 13", days: 1, revenue: 2.4, gop: -1.2, phase: 3 },
  { code: "MRI", name: "Residence Inn Memphis Downtown", updated: "Jul 11", days: 3, revenue: -0.7, gop: -2.1, phase: 4 },
  { code: "WIN", name: "Courtyard Winston-Salem", updated: "Jul 12", days: 2, revenue: 1.1, gop: 0.3, phase: 5 },
  { code: "FFA", name: "Fairfield Inn & Suites Arlington", updated: "Jul 13", days: 1, revenue: 2.0, gop: 1.4, phase: 6 },
  { code: "FFC", name: "Fairfield Inn & Suites Collierville", updated: "Jul 12", days: 2, revenue: 0.4, gop: 1.0, phase: 7 },
  { code: "HH2", name: "Hampton Inn Hilton Head", updated: "Jul 13", days: 1, revenue: 3.1, gop: 2.2, phase: 8 },
  { code: "HWJ", name: "Homewood Suites by Hilton Jackson", updated: "Jul 11", days: 3, revenue: 0.8, gop: 0.2, phase: 9 },
  { code: "SHA", name: "SpringHill Suites Arlington", updated: "Jul 12", days: 2, revenue: 1.7, gop: 1.1, phase: 10 }
];
const revenueOffsets = [1.0, -0.7, 0.3, 1.2, -0.5, 0.8, -0.2, -1.1, 0.6, -0.4, 1.3, 0.1];
const gopOffsets = [-0.4, 1.1, -0.8, 0.5, -1.2, 0.2, 1.0, -0.6, -1.0, 0.8, -0.3, 1.2];

const riskRows = [
  ["PPK - Four Points Memphis East", "-$184K", "-$96K", "-2.4 pts", "-$0.42", "+$1.21", "-18%", "Critical"],
  ["LKP - Grand Adirondack Hotel", "-$112K", "-$61K", "-1.8 pts", "+$1.16", "+$0.74", "+4%", "Critical"],
  ["HMB - Hampton Inn Myrtle Beach Northwood", "+$74K", "-$28K", "-1.2 pts", "+$0.63", "+$0.88", "+12%", "Watch"],
  ["JHW - Hampton Inn Jackson Hole", "-$39K", "-$17K", "-0.6 pts", "+$0.24", "-$0.12", "-5%", "Watch"],
  ["MRI - Residence Inn Memphis Downtown", "+$18K", "-$9K", "-0.4 pts", "+$0.19", "+$0.21", "+3%", "Watch"],
  ["WIN - Courtyard Winston-Salem", "-$12K", "+$2K", "+0.2 pts", "-$0.11", "-$0.18", "+2%", "Watch"],
  ["FFA - Fairfield Inn & Suites Arlington", "+$22K", "+$8K", "+0.1 pts", "-$0.38", "-$0.22", "+8%", "On track"],
  ["FFC - Fairfield Inn & Suites Collierville", "+$14K", "+$6K", "+0.2 pts", "-$0.17", "-$0.09", "+6%", "On track"],
  ["HH2 - Hampton Inn Hilton Head", "+$46K", "+$21K", "+0.4 pts", "-$0.71", "+$0.04", "+15%", "On track"],
  ["HWJ - Homewood Suites Hilton Jackson", "+$19K", "+$7K", "+0.1 pts", "-$0.13", "-$0.15", "+5%", "On track"],
  ["SHA - SpringHill Suites Arlington", "+$31K", "+$14K", "+0.3 pts", "-$0.29", "-$0.19", "+9%", "On track"]
];

const cporHotels = [
  { hotel: "LKP - Grand Adirondack Hotel", cost: 47.2, cpor: 5.77, budget: 41.8, budgetCpor: 5.10, prior: 5.42, rooms: 8180 },
  { hotel: "PPK - Four Points Memphis East", cost: 38.7, cpor: 5.31, budget: 36.0, budgetCpor: 4.94, prior: 5.05, rooms: 7288 },
  { hotel: "HMB - Hampton Inn Myrtle Beach Northwood", cost: 54.3, cpor: 4.96, budget: 52.8, budgetCpor: 4.83, prior: 4.91, rooms: 10948 },
  { hotel: "JHW - Hampton Inn Jackson Hole", cost: 35.4, cpor: 4.72, budget: 36.5, budgetCpor: 4.87, prior: 4.80, rooms: 7500 },
  { hotel: "MRI - Residence Inn Memphis Downtown", cost: 41.9, cpor: 4.41, budget: 47.1, budgetCpor: 4.96, prior: 4.60, rooms: 9501 },
  { hotel: "WIN - Courtyard Winston-Salem", cost: 32.1, cpor: 4.14, budget: 35.5, budgetCpor: 4.58, prior: 4.37, rooms: 7754 },
  { hotel: "FFA - Fairfield Inn & Suites Arlington", cost: 36.8, cpor: 4.09, budget: 39.0, budgetCpor: 4.34, prior: 4.28, rooms: 8998 },
  { hotel: "FFC - Fairfield Inn & Suites Collierville", cost: 28.4, cpor: 3.98, budget: 30.2, budgetCpor: 4.23, prior: 4.11, rooms: 7136 },
  { hotel: "HH2 - Hampton Inn Hilton Head", cost: 44.0, cpor: 3.91, budget: 47.5, budgetCpor: 4.22, prior: 4.06, rooms: 11253 },
  { hotel: "HWJ - Homewood Suites Hilton Jackson", cost: 29.2, cpor: 3.84, budget: 31.4, budgetCpor: 4.13, prior: 3.99, rooms: 7604 },
  { hotel: "SHA - SpringHill Suites Arlington", cost: 33.6, cpor: 3.76, budget: 36.1, budgetCpor: 4.04, prior: 3.92, rooms: 8936 }
];

function setView(name) {
  const selected = views.includes(name) ? name : "outlook";
  document.querySelectorAll(".concept-tabs button").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.view === selected));
  });
  views.forEach((view) => {
    document.getElementById(`view-${view}`).hidden = view !== selected;
  });
  const url = new URL(window.location.href);
  url.searchParams.set("view", selected);
  window.history.replaceState({}, "", url);
}

function hotelMonthValue(hotel, monthIndex) {
  return {
    revenue: hotel.revenue + revenueOffsets[(monthIndex + hotel.phase) % revenueOffsets.length],
    gop: hotel.gop + gopOffsets[(monthIndex + hotel.phase) % gopOffsets.length]
  };
}

function outlookStatus(value) {
  if (value.revenue <= -4 || value.gop <= -6) return "bad";
  if (value.revenue < 0 || value.gop < 0) return "watch";
  return "good";
}

function createHotelButton(label, monthIndex = selectedStartMonth) {
  const button = document.createElement("button");
  button.className = "hotel-link";
  button.type = "button";
  button.textContent = label;
  button.addEventListener("click", () => openHotel(label, monthIndex));
  return button;
}

function renderOutlook() {
  const horizon = getHorizon();
  const metric = document.getElementById("outlookMetric").value;
  const head = document.getElementById("outlookHead");
  head.replaceChildren();
  ["Hotel", "Forecast updated"].forEach((label) => {
    const cell = document.createElement("th");
    cell.textContent = label;
    head.appendChild(cell);
  });
  horizon.months.forEach((monthIndex) => {
    const cell = document.createElement("th");
    cell.textContent = months[monthIndex];
    if (monthIndex <= 4) {
      const basis = document.createElement("small");
      basis.textContent = "Actual";
      cell.appendChild(basis);
    }
    head.appendChild(cell);
  });
  const openCell = document.createElement("th");
  openCell.textContent = "Detail";
  head.appendChild(openCell);

  const body = document.getElementById("outlookBody");
  body.replaceChildren();
  let troubleCount = 0;
  outlookHotels.forEach((hotel) => {
    const row = document.createElement("tr");
    const hotelCell = document.createElement("td");
    hotelCell.appendChild(createHotelButton(`${hotel.code} - ${hotel.name}`));
    row.appendChild(hotelCell);

    const freshnessCell = document.createElement("td");
    const freshness = document.createElement("span");
    freshness.className = `freshness ${hotel.days > 14 ? "stale" : hotel.days > 7 ? "watch" : "current"}`;
    freshness.textContent = hotel.days > 7 ? `${hotel.updated} · ${hotel.days} days` : hotel.updated;
    freshness.title = hotel.days > 7 ? "Forecast may need GM review" : "Forecast recently updated";
    freshnessCell.appendChild(freshness);
    row.appendChild(freshnessCell);

    horizon.months.forEach((monthIndex) => {
      const value = hotelMonthValue(hotel, monthIndex);
      const status = outlookStatus(value);
      if (status === "bad") troubleCount += 1;
      const cell = document.createElement("td");
      cell.className = `outlook-cell ${status}`;
      const monthButton = document.createElement("button");
      monthButton.className = "month-cell-button";
      monthButton.type = "button";
      monthButton.setAttribute("aria-label", `Open ${hotel.code} ${months[monthIndex]} detail`);
      monthButton.addEventListener("click", () => openHotel(`${hotel.code} - ${hotel.name}`, monthIndex));
      const basis = document.createElement("small");
      basis.className = "cell-basis";
      basis.textContent = monthIndex <= 4 ? "A" : "F";
      monthButton.appendChild(basis);
      if (metric !== "gop") {
        const revenue = document.createElement("span");
        revenue.textContent = `${metric === "combined" ? "Rev " : ""}${value.revenue >= 0 ? "+" : ""}${value.revenue.toFixed(1)}%`;
        monthButton.appendChild(revenue);
      }
      if (metric !== "revenue") {
        const gop = document.createElement("span");
        gop.textContent = `${metric === "combined" ? "GOP " : ""}${value.gop >= 0 ? "+" : ""}${value.gop.toFixed(1)}%`;
        monthButton.appendChild(gop);
      }
      cell.appendChild(monthButton);
      row.appendChild(cell);
    });

    const detailCell = document.createElement("td");
    const detail = document.createElement("button");
    detail.className = "detail-arrow";
    detail.type = "button";
    detail.setAttribute("aria-label", `Open ${hotel.code} detail`);
    detail.textContent = "View";
    detail.addEventListener("click", () => openHotel(`${hotel.code} - ${hotel.name}`, selectedStartMonth));
    detailCell.appendChild(detail);
    row.appendChild(detailCell);
    body.appendChild(row);
  });

  const titleBasis = horizon.months.length === 1 ? (horizon.months[0] <= 4 ? "actual" : "forecast") : "actual and forecast";
  document.getElementById("outlookMatrixTitle").textContent = `${horizon.label} ${titleBasis} vs budget`;
  document.getElementById("outlookTroubleCount").textContent = troubleCount;
}

function setHorizon(name) {
  selectedHorizon = ["month", "3m", "roy", "fy"].includes(name) ? name : "month";
  document.querySelectorAll(".horizon-switch button").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.horizon === selectedHorizon));
  });
  renderOutlook();
  const url = new URL(window.location.href);
  url.searchParams.set("horizon", selectedHorizon);
  window.history.replaceState({}, "", url);
}

function classifyRisk(value, column) {
  if (column === 7) return value === "Critical" ? "bad" : value === "Watch" ? "watch" : "good";
  const negativeBad = [1, 2, 3, 6].includes(column);
  const positiveBad = [4, 5].includes(column);
  const unfavorable = negativeBad ? value.startsWith("-") : positiveBad && value.startsWith("+");
  if (unfavorable) return value.includes("184") || value.includes("96") || value.includes("2.4") || value.includes("1.21") || value.includes("18%") ? "bad" : "watch";
  return "good";
}

function renderRisk() {
  const body = document.getElementById("riskBody");
  body.replaceChildren();
  riskRows.forEach((values) => {
    const row = document.createElement("tr");
    values.forEach((value, column) => {
      const cell = document.createElement("td");
      if (column === 0) {
        cell.appendChild(createHotelButton(value));
      } else if (column === 7) {
        const dot = document.createElement("span");
        dot.className = `overall-dot ${classifyRisk(value, column)}`;
        dot.textContent = value;
        cell.appendChild(dot);
      } else {
        cell.className = `heat-cell ${classifyRisk(value, column)}`;
        cell.textContent = value;
      }
      row.appendChild(cell);
    });
    body.appendChild(row);
  });
}

function formatMoney(value) {
  const sign = value < 0 ? "-" : value > 0 ? "+" : "";
  return `${sign}$${Math.abs(value).toFixed(1)}K`;
}

function selectedFactor() {
  const checked = [...document.querySelectorAll("#itemList input:checked")];
  return { checked, factor: checked.reduce((total, input) => total + Number(input.dataset.factor), 0) };
}

function renderCpor() {
  const { checked, factor } = selectedFactor();
  const effective = factor || 0;
  const chips = document.getElementById("selectedItems");
  chips.replaceChildren();
  if (!checked.length) {
    const chip = document.createElement("span");
    chip.className = "item-chip";
    chip.textContent = "Choose at least one item";
    chips.appendChild(chip);
  } else {
    checked.forEach((input) => {
      const chip = document.createElement("span");
      chip.className = "item-chip";
      chip.textContent = input.dataset.label;
      chips.appendChild(chip);
    });
  }

  const title = checked.length === 1 ? checked[0].dataset.label.replace(/ \[.*$/, "") : `${checked.length} selected items`;
  document.getElementById("cporTableTitle").textContent = `${title} CPOR`;
  document.getElementById("selectedCpor").textContent = `$${(4.84 * effective).toFixed(2)}`;
  document.getElementById("selectedCost").textContent = `$${Math.round(496 * effective)}K`;
  document.getElementById("selectedBudgetCpor").textContent = `$${(5.15 * effective).toFixed(2)}`;

  const body = document.getElementById("cporBody");
  body.replaceChildren();
  cporHotels.forEach((hotel) => {
    const values = [
      hotel.hotel,
      `$${(hotel.cost * effective).toFixed(1)}K`,
      `$${(hotel.cpor * effective).toFixed(2)}`,
      `$${(hotel.budget * effective).toFixed(1)}K`,
      `$${(hotel.budgetCpor * effective).toFixed(2)}`,
      formatMoney((hotel.cost - hotel.budget) * effective),
      `${hotel.cpor >= hotel.budgetCpor ? "+" : "-"}$${Math.abs(hotel.cpor - hotel.budgetCpor).toFixed(2)}`,
      `$${(hotel.prior * effective).toFixed(2)}`,
      hotel.rooms.toLocaleString()
    ];
    const row = document.createElement("tr");
    values.forEach((value, index) => {
      const cell = document.createElement("td");
      if (index === 0) cell.appendChild(createHotelButton(value));
      else cell.textContent = value;
      if ((index === 5 || index === 6) && value.startsWith("+")) cell.className = "bad";
      if ((index === 5 || index === 6) && value.startsWith("-")) cell.className = "good";
      row.appendChild(cell);
    });
    body.appendChild(row);
  });
}

function setDetailView(name) {
  document.querySelectorAll(".drawer-tabs button").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.detail === name));
  });
  document.querySelectorAll(".drawer-view").forEach((view) => {
    view.hidden = view.id !== `detail-${name}`;
  });
}

function formatAmount(value) {
  return value >= 1 ? `$${value.toFixed(2)}M` : `$${Math.round(value * 1000)}K`;
}

function formatSignedAmount(value) {
  if (Math.abs(value) < 0.0005) return "$0K";
  const sign = value > 0 ? "+" : "-";
  const absolute = Math.abs(value);
  return absolute >= 1 ? `${sign}$${absolute.toFixed(2)}M` : `${sign}$${Math.round(absolute * 1000)}K`;
}

function hotelMonthNumbers(hotel, monthIndex) {
  const seasonal = [.83, .86, .93, .97, 1.02, 1.08, 1.17, 1.12, 1.04, .98, .89, .91];
  const variance = hotelMonthValue(hotel, monthIndex);
  const revenueBudget = (.95 + hotel.phase * .025) * seasonal[monthIndex];
  const revenueCurrent = revenueBudget * (1 + variance.revenue / 100);
  const budgetMargin = .31 + (hotel.phase % 4) * .009;
  const gopBudget = revenueBudget * budgetMargin;
  const gopCurrent = gopBudget * (1 + variance.gop / 100);
  const roomsBudget = Math.round((6400 + hotel.phase * 210) * seasonal[monthIndex]);
  const roomsCurrent = Math.round(roomsBudget * (1 + variance.revenue * .45 / 100));
  const budgetCpor = 30.7 + (hotel.phase % 5) * .38;
  const currentCpor = budgetCpor * (1 - variance.gop * .0018);
  return {
    basis: monthIndex <= 4 ? "Actual" : "Forecast",
    revenueBudget,
    revenueCurrent,
    revenueVariance: revenueCurrent - revenueBudget,
    gopBudget,
    gopCurrent,
    gopVariance: gopCurrent - gopBudget,
    budgetMargin: gopBudget / revenueBudget,
    currentMargin: gopCurrent / revenueCurrent,
    roomsBudget,
    roomsCurrent,
    budgetCpor,
    currentCpor
  };
}

function renderDrawerMonthNav() {
  const nav = document.getElementById("drawerMonthNav");
  nav.replaceChildren();
  months.forEach((month, monthIndex) => {
    const button = document.createElement("button");
    button.type = "button";
    button.setAttribute("aria-pressed", String(monthIndex === selectedDrawerMonth));
    button.className = monthIndex <= 4 ? "actual" : "forecast";
    button.textContent = month;
    button.addEventListener("click", () => selectDrawerMonth(monthIndex));
    nav.appendChild(button);
  });
}

function renderHotelYearTable() {
  const body = document.getElementById("hotelMonthTable");
  body.replaceChildren();
  months.forEach((month, monthIndex) => {
    const numbers = hotelMonthNumbers(selectedDrawerHotel, monthIndex);
    const values = [numbers.basis, formatAmount(numbers.revenueCurrent), formatAmount(numbers.revenueBudget), formatSignedAmount(numbers.revenueVariance), formatAmount(numbers.gopCurrent), formatAmount(numbers.gopBudget), formatSignedAmount(numbers.gopVariance)];
    const row = document.createElement("tr");
    if (monthIndex === selectedDrawerMonth) row.className = "selected-month-row";
    const monthCell = document.createElement("td");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "month-row-link";
    button.textContent = month;
    button.addEventListener("click", () => selectDrawerMonth(monthIndex));
    monthCell.appendChild(button);
    row.appendChild(monthCell);
    values.forEach((value, index) => {
      const cell = document.createElement("td");
      cell.textContent = value;
      if ((index === 3 || index === 6) && value.startsWith("-")) cell.className = "bad";
      if ((index === 3 || index === 6) && value.startsWith("+")) cell.className = "good";
      row.appendChild(cell);
    });
    body.appendChild(row);
  });
}

function renderPnl(numbers) {
  const payrollBudget = numbers.revenueBudget * .19;
  const payrollCurrent = payrollBudget * (1 + Math.max(-.04, (numbers.budgetMargin - numbers.currentMargin) * 1.8));
  const roomsExpenseBudget = numbers.revenueBudget * .135;
  const roomsExpenseCurrent = roomsExpenseBudget * (numbers.currentCpor / numbers.budgetCpor);
  const lines = [
    ["Total operating revenue", numbers.revenueCurrent, numbers.revenueBudget, false],
    ["Rooms payroll", payrollCurrent, payrollBudget, true],
    ["Rooms expense", roomsExpenseCurrent, roomsExpenseBudget, true],
    ["GOP", numbers.gopCurrent, numbers.gopBudget, false]
  ];
  const body = document.getElementById("pnlBody");
  body.replaceChildren();
  lines.forEach(([label, current, budget, expense]) => {
    const variance = current - budget;
    const row = document.createElement("tr");
    [label, formatAmount(current), formatAmount(budget), formatSignedAmount(variance)].forEach((value, index) => {
      const cell = document.createElement("td");
      cell.textContent = value;
      if (index === 3) {
        const unfavorable = expense ? variance > 0 : variance < 0;
        cell.className = unfavorable ? "bad" : "good";
      }
      row.appendChild(cell);
    });
    body.appendChild(row);
  });
}

function selectDrawerMonth(monthIndex) {
  selectedDrawerMonth = monthIndex;
  const numbers = hotelMonthNumbers(selectedDrawerHotel, monthIndex);
  const basis = numbers.basis;
  document.getElementById("drawerHotelMeta").textContent = `${months[monthIndex]} 2026 ${basis.toLowerCase()}`;
  const alert = document.getElementById("drawerForecastAlert");
  if (basis === "Actual") {
    alert.className = "drawer-alert current";
    alert.querySelector("strong").textContent = "Certified actual";
    document.getElementById("drawerForecastText").textContent = "Accounting-certified monthly result";
  } else {
    alert.className = `drawer-alert ${selectedDrawerHotel.days > 14 ? "stale" : selectedDrawerHotel.days > 7 ? "watch" : "current"}`;
    alert.querySelector("strong").textContent = "Forecast freshness";
    document.getElementById("drawerForecastText").textContent = selectedDrawerHotel.days > 7 ? `Last changed ${selectedDrawerHotel.updated}, GM confirmation recommended` : `Changed ${selectedDrawerHotel.updated}, ${selectedDrawerHotel.days} day${selectedDrawerHotel.days === 1 ? "" : "s"} ago`;
  }
  document.getElementById("drawerRevenueLabel").textContent = `${basis} revenue`;
  document.getElementById("drawerRevenue").textContent = formatAmount(numbers.revenueCurrent);
  document.getElementById("drawerRevenueCompare").textContent = `Budget ${formatAmount(numbers.revenueBudget)} · ${formatSignedAmount(numbers.revenueVariance)}`;
  document.getElementById("drawerGopLabel").textContent = `${basis} GOP`;
  document.getElementById("drawerGop").textContent = formatAmount(numbers.gopCurrent);
  document.getElementById("drawerGopCompare").textContent = `Budget ${formatAmount(numbers.gopBudget)} · ${formatSignedAmount(numbers.gopVariance)}`;
  document.getElementById("drawerMargin").textContent = `${(numbers.currentMargin * 100).toFixed(1)}%`;
  document.getElementById("drawerMarginCompare").textContent = `Budget ${(numbers.budgetMargin * 100).toFixed(1)}% · ${numbers.currentMargin >= numbers.budgetMargin ? "+" : ""}${((numbers.currentMargin - numbers.budgetMargin) * 100).toFixed(1)} pts`;
  document.getElementById("drawerRooms").textContent = numbers.roomsCurrent.toLocaleString();
  document.getElementById("drawerCporCompare").textContent = `Rooms CPOR $${numbers.currentCpor.toFixed(2)} · Budget $${numbers.budgetCpor.toFixed(2)}`;
  document.getElementById("pnlMonthLabel").textContent = `${months[monthIndex]} ${basis.toLowerCase()}`;
  document.getElementById("pnlBasisHeader").textContent = basis;
  renderDrawerMonthNav();
  renderHotelYearTable();
  renderPnl(numbers);
  const url = new URL(window.location.href);
  url.searchParams.set("month", String(monthIndex + 1));
  window.history.replaceState({}, "", url);
}

function openHotel(label, monthIndex = selectedStartMonth) {
  const code = label.split(" ")[0];
  const hotel = outlookHotels.find((candidate) => candidate.code === code) || outlookHotels[0];
  selectedDrawerHotel = hotel;
  document.getElementById("drawerHotelName").textContent = `${hotel.code} - ${hotel.name}`;
  selectDrawerMonth(monthIndex);
  setDetailView("performance");
  document.getElementById("drawerOverlay").hidden = false;
  document.getElementById("hotelDrawer").hidden = false;
  document.body.classList.add("drawer-open");
  const url = new URL(window.location.href);
  url.searchParams.set("hotel", hotel.code);
  window.history.replaceState({}, "", url);
  document.getElementById("closeDrawer").focus();
}

function closeHotel() {
  document.getElementById("drawerOverlay").hidden = true;
  document.getElementById("hotelDrawer").hidden = true;
  document.body.classList.remove("drawer-open");
  const url = new URL(window.location.href);
  url.searchParams.delete("hotel");
  url.searchParams.delete("month");
  window.history.replaceState({}, "", url);
}

document.querySelectorAll(".concept-tabs button").forEach((button) => {
  button.addEventListener("click", () => setView(button.dataset.view));
});
document.querySelectorAll(".horizon-switch button").forEach((button) => {
  button.addEventListener("click", () => setHorizon(button.dataset.horizon));
});
document.getElementById("outlookMetric").addEventListener("change", renderOutlook);
document.getElementById("outlookMonth").addEventListener("change", (event) => {
  selectedStartMonth = Number(event.target.value);
  renderOutlook();
  const url = new URL(window.location.href);
  url.searchParams.set("month", String(selectedStartMonth + 1));
  window.history.replaceState({}, "", url);
});
document.querySelectorAll("#itemList input").forEach((input) => input.addEventListener("change", renderCpor));
document.getElementById("itemSearch").addEventListener("input", (event) => {
  const query = event.target.value.trim().toLowerCase();
  document.querySelectorAll("#itemList label").forEach((label) => {
    label.hidden = !label.textContent.toLowerCase().includes(query);
  });
});
document.querySelectorAll(".picker-toggle button").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll(".picker-toggle button").forEach((candidate) => candidate.setAttribute("aria-pressed", String(candidate === button)));
  });
});
document.querySelectorAll(".drawer-tabs button").forEach((button) => {
  button.addEventListener("click", () => setDetailView(button.dataset.detail));
});
document.getElementById("closeDrawer").addEventListener("click", closeHotel);
document.getElementById("drawerOverlay").addEventListener("click", closeHotel);
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !document.getElementById("hotelDrawer").hidden) closeHotel();
});

renderRisk();
renderCpor();
const initialParams = new URLSearchParams(window.location.search);
const initialMonth = Number(initialParams.get("month")) - 1;
if (Number.isInteger(initialMonth) && initialMonth >= 0 && initialMonth < 12) selectedStartMonth = initialMonth;
document.getElementById("outlookMonth").value = String(selectedStartMonth);
setHorizon(initialParams.get("horizon") || "month");
setView(initialParams.get("view") || "outlook");
const initialHotel = outlookHotels.find((hotel) => hotel.code === initialParams.get("hotel"));
if (initialHotel) openHotel(`${initialHotel.code} - ${initialHotel.name}`, selectedStartMonth);
