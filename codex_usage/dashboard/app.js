const state = { data: null, range: 30, model: "all", chart: "tokens", activityMetric: "tokens", quotaMetric: "remaining", modelMetric: "tokens", modelSlice: false, day: null };
const defaultThemeColor = "#966a3f";
const theme = { hue: 30, saturation: 41 };
const numberFormat = new Intl.NumberFormat("uk-UA", { maximumFractionDigits: 0 });
const averageFormat = new Intl.NumberFormat("uk-UA", { maximumFractionDigits: 1 });
const money = (value) => {
  const precision = value > 0 && value < 0.01 ? (value < 0.0001 ? 6 : 4) : 2;
  return new Intl.NumberFormat("en-US", {
    style: "currency", currency: "USD", minimumFractionDigits: precision, maximumFractionDigits: precision
  }).format(value);
};
const byId = (id) => document.getElementById(id);
const tokenCount = (value) => {
  if (value >= 1_000_000_000) return `${(value / 1_000_000_000).toFixed(1)}B`;
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`;
  if (value >= 10_000) return `${Math.round(value / 1_000)}K`;
  return numberFormat.format(value);
};
const dateObject = (value) => new Date(`${value}T12:00:00`);
const dateLabel = (value, options = { day: "numeric", month: "short" }) =>
  dateObject(value).toLocaleDateString("uk-UA", options);
const activityLevel = (value, maximum) =>
  value && maximum ? Math.ceil(Math.sqrt(value / maximum) * 5) : 0;
const activityColor = (value, minimum, maximum) => {
  const relative = maximum > minimum ? (value - minimum) / (maximum - minimum) : 1;
  const intensity = value > 0 && maximum ? 0.08 + Math.max(0, Math.min(relative, 1)) * 0.92 : 0;
  const lightness = 94 - 71 * intensity;
  const saturation = theme.saturation / 100;
  const light = lightness / 100;
  const chroma = (1 - Math.abs(2 * light - 1)) * saturation;
  const hue = theme.hue / 60;
  const x = chroma * (1 - Math.abs(hue % 2 - 1));
  const channels = hue < 1 ? [chroma, x, 0] : hue < 2 ? [x, chroma, 0]
    : hue < 3 ? [0, chroma, x] : hue < 4 ? [0, x, chroma]
      : hue < 5 ? [x, 0, chroma] : [chroma, 0, x];
  const luminance = channels.map((channel) => {
    const value = channel + light - chroma / 2;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  }).reduce((sum, value, index) => sum + value * [0.2126, 0.7152, 0.0722][index], 0);
  return { color: `hsl(${theme.hue} ${theme.saturation}% ${lightness}%)`, dark: luminance <= 0.179 };
};

function applyTheme(color) {
  const channels = [1, 3, 5].map((index) => parseInt(color.slice(index, index + 2), 16) / 255);
  const [red, green, blue] = channels;
  const maximum = Math.max(...channels);
  const minimum = Math.min(...channels);
  const delta = maximum - minimum;
  const lightness = (maximum + minimum) / 2;
  theme.saturation = delta ? Math.round(delta / (1 - Math.abs(2 * lightness - 1)) * 100) : 0;
  const hue = !delta ? 0 : maximum === red ? ((green - blue) / delta) % 6
    : maximum === green ? (blue - red) / delta + 2 : (red - green) / delta + 4;
  theme.hue = (Math.round(hue * 60) + 360) % 360;
  document.documentElement.style.setProperty("--theme-hue", theme.hue);
  document.documentElement.style.setProperty("--theme-saturation", `${theme.saturation}%`);
  byId("theme-color").value = color;
  if (state.data) renderWeekdayHeatmap();
}

function filteredModels(day, model = state.model) {
  return model === "all" ? day.models : day.models.filter((row) => row.model === model);
}

function totals(rows) {
  return rows.reduce((sum, row) => {
    sum.input += row.input;
    sum.cached += row.cached;
    sum.output += row.output;
    sum.reasoning += row.reasoning;
    sum.cost += row.cost;
    sum.unpriced += row.unpriced_calls;
    return sum;
  }, { input: 0, cached: 0, output: 0, reasoning: 0, cost: 0, unpriced: 0 });
}

function pointsFor(days) {
  if (days === "months") {
    const end = dateObject(state.data.end);
    const currentMonth = `${end.getFullYear()}-${String(end.getMonth() + 1).padStart(2, "0")}`;
    return Array.from({ length: 6 }, (_, index) => {
      const month = new Date(end.getFullYear(), end.getMonth() - 5 + index, 1, 12);
      const key = `${month.getFullYear()}-${String(month.getMonth() + 1).padStart(2, "0")}`;
      const byModel = new Map();
      for (const day of state.data.days) {
        if (!day.date.startsWith(key)) continue;
        for (const row of filteredModels(day)) {
          if (!byModel.has(row.model)) {
            byModel.set(row.model, {
              model: row.model, input: 0, cached: 0, output: 0, reasoning: 0,
              cost: 0, unpriced_calls: 0
            });
          }
          const total = byModel.get(row.model);
          total.input += row.input;
          total.cached += row.cached;
          total.output += row.output;
          total.reasoning += row.reasoning;
          total.cost += row.cost;
          total.unpriced_calls += row.unpriced_calls;
        }
      }
      const models = [...byModel.values()];
      const values = totals(models);
      const date = `${key}-01`;
      const partial = key === currentMonth;
      const monthLabel = dateLabel(date, { month: "long", year: "numeric" });
      return {
        ...values, date, models, partial,
        label: partial ? `${monthLabel} · поточний, неповний` : monthLabel,
        axisLabel: `${dateLabel(date, { month: "short", year: "2-digit" })}${partial ? "*" : ""}`
      };
    });
  }
  return state.data.days.slice(-days).map((day) => {
    const rows = filteredModels(day);
    return { ...totals(rows), date: day.date, models: rows };
  });
}

function costLabel(value, unpriced) {
  if (unpriced && !value) return "ціна —";
  return money(value);
}

function resetLabel(window) {
  if (!window.resets_at) return "Час скидання невідомий";
  const minutes = Math.ceil((window.resets_at * 1000 - Date.now()) / 60000);
  if (minutes <= 0) return "Очікуємо нові дані";
  const hours = Math.floor(minutes / 60);
  const duration = hours >= 24 ? `${Math.floor(hours / 24)}д ${hours % 24}г`
    : hours ? `${hours}г ${minutes % 60}хв` : `${minutes}хв`;
  const resetTime = new Date(window.resets_at * 1000).toLocaleTimeString("uk-UA", {
    hour: "2-digit", minute: "2-digit"
  });
  return `Скидання о ${resetTime} · через ${duration}`;
}

function renderQuota(quota) {
  const renderWindow = (prefix, window, expectedMinutes) => {
    const available = window?.minutes === expectedMinutes;
    const used = available ? Math.max(0, Math.min(100, Math.round(window.used))) : 0;
    const value = available ? (state.quotaMetric === "used" ? used : 100 - used) : 0;
    byId(`${prefix}-used`).textContent = available ? `${value}%` : "—";
    const bar = byId(`${prefix}-bar`);
    bar.classList.toggle("is-low", available && used >= 80);
    if (available) bar.setAttribute("aria-valuenow", String(value));
    else bar.removeAttribute("aria-valuenow");
    const action = state.quotaMetric === "used" ? "Використано" : "Залишилося";
    const label = expectedMinutes === 300 ? "5-годинного" : "7-денного";
    bar.setAttribute("aria-label", `${action} ${label} ліміту`);
    bar.firstElementChild.style.width = `${value}%`;
    byId(`${prefix}-reset`).textContent = available
      ? resetLabel(window)
      : "Дані цього ліміту недоступні";
  };

  const windows = [quota?.primary, quota?.secondary];
  renderWindow("quota-five", windows.find((window) => window?.minutes === 300), 300);
  renderWindow("quota-week", windows.find((window) => window?.minutes === 10080), 10080);
  byId("quota-snapshot").textContent = quota?.snapshot
    ? `Знімок: ${new Date(quota.snapshot).toLocaleString("uk-UA", {
      day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"
    })}`
    : "Немає знімка лімітів у логах Codex";
}

function updateMonthForecast() {
  const [year, month, elapsedDays] = state.data.end.split("-").map(Number);
  const monthKey = `${year}-${String(month).padStart(2, "0")}`;
  const daysInMonth = new Date(year, month, 0).getDate();
  const actual = totals(state.data.days
    .filter((day) => day.date.startsWith(monthKey))
    .flatMap((day) => filteredModels(day)));
  const actualTokens = actual.input + actual.output;
  const projectedTokens = Math.round(actualTokens / elapsedDays * daysInMonth);
  const projectedCost = actual.cost / elapsedDays * daysInMonth;
  const model = state.model === "all" ? "усі моделі" : state.model;
  byId("forecast-days").textContent = `${elapsedDays}/${daysInMonth} днів`;
  byId("forecast-caption").textContent = `Оцінка за середнім темпом від початку місяця · ${model}.`;
  byId("forecast-tokens").textContent = tokenCount(projectedTokens);
  byId("forecast-tokens-values").textContent = `Зараз ${tokenCount(actualTokens)} токенів`;
  byId("forecast-cost").textContent = costLabel(projectedCost, actual.unpriced);
  byId("forecast-cost-values").textContent = `Зараз ${costLabel(actual.cost, actual.unpriced)}`;
}

function aggregateModels(points) {
  const models = new Map();
  for (const point of points) {
    for (const row of point.models) {
      if (!models.has(row.model)) {
        models.set(row.model, { model: row.model, input: 0, cached: 0, output: 0, cost: 0, unpriced: 0 });
      }
      const total = models.get(row.model);
      total.input += row.input;
      total.cached += row.cached;
      total.output += row.output;
      total.cost += row.cost;
      total.unpriced += row.unpriced_calls;
    }
  }
  return [...models.values()].sort((a, b) => b.input + b.output - (a.input + a.output));
}

function renderModelRows(points) {
  const selectedPoint = state.modelSlice ? points.find((point) => point.date === state.day) : null;
  const isMessages = state.modelMetric === "messages";
  const start = selectedPoint ? selectedPoint.date : activityStartDate();
  const end = selectedPoint && state.range !== "months" ? selectedPoint.date : state.data.end;
  const month = selectedPoint && state.range === "months" ? selectedPoint.date.slice(0, 7) : null;
  const messageCounts = new Map();
  if (isMessages) {
    for (const row of state.data.activity || []) {
      if (row.date < start || row.date > end || (month && !row.date.startsWith(month)) || !row.messages) continue;
      messageCounts.set(row.model, (messageCounts.get(row.model) || 0) + row.messages);
    }
  }
  const models = isMessages
    ? [...messageCounts].map(([model, messages]) => ({ model, messages })).sort((a, b) => b.messages - a.messages)
    : aggregateModels(selectedPoint ? [selectedPoint] : points);
  const messageTotal = models.reduce((sum, model) => sum + (model.messages || 0), 0);
  const body = byId("model-rows");
  body.replaceChildren();
  byId("model-count").textContent = `Моделей: ${models.length}`;
  byId("models-period").textContent = selectedPoint
    ? `Зріз: ${selectedPoint.label || dateLabel(selectedPoint.date, { day: "numeric", month: "long", year: "numeric" })}`
    : (state.range === "months" ? "Увесь період: 6 календарних місяців" : `Увесь період: ${state.range} днів`);
  byId("models-period-button").hidden = !selectedPoint;
  byId("models-value-heading").textContent = isMessages ? "Повідомлення" : "Токени";
  byId("models-extra-heading").textContent = isMessages ? "Частка" : "Оцінка";
  byId("models-note").textContent = isMessages
    ? "Твої повідомлення за контекстом моделі в журналі; модель може бути неточною. Частка — від усіх повідомлень, включно з unknown."
    : "Натисни назву моделі, щоб відфільтрувати графік.";
  if (!models.length) {
    const row = document.createElement("tr");
    row.innerHTML = '<td colspan="3" class="empty-cell">За цей період немає використання.</td>';
    body.append(row);
    return;
  }
  const maxTokens = isMessages ? 1 : Math.max(...models.map((row) => row.input + row.output), 1);
  for (const model of models) {
    const row = document.createElement("tr");
    row.className = `model-row${state.model === model.model ? " selected" : ""}`;
    const name = document.createElement("td");
    name.className = "model-cell";
    const dot = document.createElement("i");
    dot.className = "model-dot";
    const label = document.createElement("span");
    label.textContent = model.model;
    name.append(dot, label);
    const tokenCell = document.createElement("td");
    tokenCell.textContent = isMessages ? numberFormat.format(model.messages) : tokenCount(model.input + model.output);
    const share = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    share.setAttribute("class", "share-bar");
    share.setAttribute("viewBox", "0 0 100 4");
    share.append(
      svgNode("rect", { x: 0, y: 0, width: 100, height: 4, rx: 2, class: "share-track" }),
      svgNode("rect", {
        x: 0, y: 0, width: isMessages ? model.messages * 100 / messageTotal : Math.max(1, (model.input + model.output) * 100 / maxTokens),
        height: 4, rx: 2, class: "share-value"
      })
    );
    tokenCell.append(share);
    const cost = document.createElement("td");
    cost.className = `model-cost${model.unpriced ? " partial" : ""}`;
    cost.textContent = isMessages ? `${averageFormat.format(model.messages * 100 / messageTotal)}%` : costLabel(model.cost, model.unpriced);
    cost.title = !isMessages && model.unpriced ? `Викликів без ціни: ${model.unpriced}` : "";
    row.append(name, tokenCell, cost);
    row.addEventListener("click", () => {
      state.model = state.model === model.model ? "all" : model.model;
      byId("model-filter").value = state.model;
      render();
    });
    body.append(row);
  }
}

function renderHeatmap() {
  const wrap = byId("activity-wrap");
  const isMessages = state.activityMetric === "messages";
  const grid = document.createElement("div");
  grid.className = "activity-grid";
  grid.setAttribute("role", "img");
  grid.setAttribute("aria-label", isMessages
    ? "Кількість повідомлень за днями тижня та годинами"
    : "Кількість токенів за днями тижня та годинами");
  const startDate = activityStartDate();
  const cellValues = new Array(7 * 24).fill(0);
  for (const row of state.data.activity || []) {
    if (row.date < startDate || row.date > state.data.end
        || (state.model !== "all" && row.model !== state.model)) continue;
    cellValues[row.weekday * 24 + row.hour] += isMessages ? row.messages : row.tokens;
  }
  const maximum = Math.max(...cellValues, 0);
  const weekdays = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"];
  grid.append(document.createElement("span"));
  for (let hour = 0; hour < 24; hour += 1) {
    const label = document.createElement("span");
    label.className = "activity-hour";
    label.textContent = hour % 3 === 0 ? String(hour).padStart(2, "0") : "";
    grid.append(label);
  }
  for (let weekday = 0; weekday < 7; weekday += 1) {
    const dayLabel = document.createElement("span");
    dayLabel.className = "activity-day";
    dayLabel.textContent = weekdays[weekday];
    grid.append(dayLabel);
    for (let hour = 0; hour < 24; hour += 1) {
      const value = cellValues[weekday * 24 + hour];
      const level = activityLevel(value, maximum);
      const cell = document.createElement("span");
      cell.className = `activity-cell level-${level}`;
      const hourLabel = `${String(hour).padStart(2, "0")}:00–${String(hour + 1).padStart(2, "0")}:00`;
      const unit = isMessages ? "повідомлень" : "токенів";
      const label = `${weekdays[weekday]}, ${hourLabel} · ${numberFormat.format(value)} ${unit}`;
      cell.title = label;
      cell.setAttribute("aria-label", label);
      cell.setAttribute("aria-describedby", "activity-tooltip");
      cell.addEventListener("pointerenter", () => {
        const tooltip = byId("activity-tooltip");
        tooltip.hidden = false;
        tooltip.style.visibility = "hidden";
        byId("activity-tooltip-time").textContent = `${weekdays[weekday]}, ${hourLabel}`;
        byId("activity-tooltip-value").textContent = numberFormat.format(value);
        byId("activity-tooltip-unit").textContent = isMessages
          ? "повідомлень · лише від тебе"
          : "токенів · input + output";
        const cellRect = cell.getBoundingClientRect();
        const tooltipRect = tooltip.getBoundingClientRect();
        const halfWidth = tooltipRect.width / 2;
        const left = Math.max(halfWidth + 8, Math.min(
          cellRect.left + cellRect.width / 2, window.innerWidth - halfWidth - 8
        ));
        tooltip.style.left = `${left}px`;
        if (cellRect.top > tooltipRect.height + 12) {
          tooltip.classList.remove("below");
          tooltip.style.top = `${cellRect.top - 8}px`;
        } else {
          tooltip.classList.add("below");
          tooltip.style.top = `${cellRect.bottom + 8}px`;
        }
        tooltip.style.visibility = "";
      });
      cell.addEventListener("pointerleave", () => {
        byId("activity-tooltip").hidden = true;
      });
      grid.append(cell);
    }
  }
  wrap.replaceChildren(grid);
  const period = state.range === "months" ? "за останні 6 календарних місяців" : `за останні ${state.range} днів`;
  const model = state.model === "all" ? "усі моделі" : state.model;
  byId("activity-title").textContent = isMessages
    ? "Повідомлення за днями й годинами"
    : "Токени за днями й годинами";
  byId("activity-caption").textContent = `${isMessages ? "Лише твої повідомлення" : "Сума input + output"} · ${period} · ${model} · локальний час.`;
}

function activityStartDate() {
  return state.range === "months"
    ? pointsFor("months")[0]?.date
    : state.data.days[Math.max(0, state.data.days.length - state.range)]?.date;
}

function averageLabel(value, isMessages) {
  if (isMessages) return averageFormat.format(value);
  if (value >= 1_000_000_000) return `${averageFormat.format(value / 1_000_000_000)}B`;
  if (value >= 1_000_000) return `${averageFormat.format(value / 1_000_000)}M`;
  if (value >= 1_000) return `${averageFormat.format(value / 1_000)}K`;
  return numberFormat.format(Math.round(value));
}

function renderWeekdayHeatmap() {
  const wrap = byId("weekday-heatmap");
  const isMessages = state.activityMetric === "messages";
  const startDate = activityStartDate();
  const weekdays = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"];
  const totalsByDay = new Array(7).fill(0);
  const dateCounts = new Array(7).fill(0);

  for (const day of state.data.days) {
    if (day.date < startDate || day.date > state.data.end) continue;
    const weekday = (dateObject(day.date).getDay() + 6) % 7;
    dateCounts[weekday] += 1;
  }
  for (const row of state.data.activity || []) {
    if (row.date < startDate || row.date > state.data.end
        || (state.model !== "all" && row.model !== state.model)) continue;
    totalsByDay[row.weekday] += isMessages ? row.messages : row.tokens;
  }

  const averages = totalsByDay.map((value, index) => dateCounts[index] ? value / dateCounts[index] : 0);
  const activeAverages = averages.filter((value) => value > 0);
  const minimum = activeAverages.length ? Math.min(...activeAverages) : 0;
  const maximum = Math.max(...averages, 0);
  const grid = document.createElement("div");
  grid.className = "weekday-grid";
  grid.setAttribute("role", "img");
  grid.setAttribute("aria-label", isMessages
    ? "Середня кількість твоїх повідомлень за днями тижня"
    : "Середня кількість токенів за днями тижня");

  for (let index = 0; index < weekdays.length; index += 1) {
    const average = averages[index];
    const cell = document.createElement("div");
    cell.className = "weekday-cell";
    const color = activityColor(average, minimum, maximum);
    cell.style.backgroundColor = color.color;
    if (color.dark) cell.classList.add("is-dark");
    const averageText = averageLabel(average, isMessages);
    const totalText = isMessages ? numberFormat.format(totalsByDay[index]) : tokenCount(totalsByDay[index]);
    const unit = isMessages ? "повідомлень" : "токенів";
    const description = `${weekdays[index]} · у середньому ${averageText} ${unit} за день · разом ${totalText} за ${dateCounts[index]} дн.`;
    cell.title = description;
    cell.setAttribute("aria-label", description);

    const label = document.createElement("span");
    label.className = "weekday-label";
    label.textContent = weekdays[index];
    const value = document.createElement("span");
    value.className = "weekday-value";
    value.textContent = averageText;
    cell.append(label, value);
    grid.append(cell);
  }

  wrap.replaceChildren(grid);
  const period = state.range === "months" ? "за 6 календарних місяців" : `за ${state.range} днів`;
  const model = state.model === "all" ? "усі моделі" : state.model;
  byId("weekday-caption").textContent = `Середнє за календарний день · ${period} · ${model}. Наведи, щоб побачити суму.`;
}

function svgNode(name, attrs = {}, text = "") {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (text) node.textContent = text;
  return node;
}

function renderPeriodComparison() {
  const label = byId("period-comparison");
  const days = state.range;
  label.hidden = days === "months" || state.data.days.length < days * 2;
  if (label.hidden) return;

  const history = state.data.days;
  const current = totals(history.slice(-days).flatMap((day) => filteredModels(day)));
  const previous = totals(history.slice(-2 * days, -days).flatMap((day) => filteredModels(day)));
  const isCost = state.chart === "cost";
  const value = isCost ? current.cost : current.input + current.output;
  const baseline = isCost ? previous.cost : previous.input + previous.output;
  const format = isCost ? money : tokenCount;
  const change = baseline
    ? (value - baseline) / baseline
    : null;
  byId("period-delta").textContent = change === null ? "—" : new Intl.NumberFormat("uk-UA", {
    style: "percent", signDisplay: "exceptZero", maximumFractionDigits: 1
  }).format(change);
  byId("period-current-label").textContent = `Останні ${days} днів`;
  byId("period-previous-label").textContent = `Попередні ${days} днів`;
  byId("period-current").textContent = format(value);
  byId("period-previous").textContent = format(baseline);
}

function renderChart(points) {
  const wrap = byId("chart-wrap");
  wrap.replaceChildren();
  const width = 920, height = 300;
  const margin = { top: 14, right: 12, bottom: 42, left: 58 };
  const plotWidth = width - margin.left - margin.right;
  const plotHeight = height - margin.top - margin.bottom;
  const isTokens = state.chart === "tokens";
  const isMonthly = state.range === "months";
  const values = points.map((point) => isTokens
    ? point.input + point.output
    : point.cost);
  const maxValue = Math.max(...values, 0);
  const scaleMax = maxValue ? maxValue * 1.12 : 1;
  const svg = svgNode("svg", {
    viewBox: `0 0 ${width} ${height}`, role: "img",
    "aria-label": isTokens
      ? (isMonthly ? "Щомісячна кількість токенів" : "Щоденна кількість токенів")
      : (isMonthly ? "Щомісячна оцінка вартості" : "Щоденна оцінка вартості")
  });
  const tooltip = document.createElement("div");
  tooltip.className = "chart-tooltip";
  tooltip.hidden = true;
  const positionTooltip = (clientX, clientY) => {
    const bounds = wrap.getBoundingClientRect();
    const left = Math.max(8, Math.min(clientX - bounds.left + 12, wrap.clientWidth - tooltip.offsetWidth - 8));
    const top = Math.max(8, Math.min(clientY - bounds.top + 12, wrap.clientHeight - tooltip.offsetHeight - 8));
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${top}px`;
  };
  const showTooltip = (point, clientX, clientY) => {
    tooltip.replaceChildren();
    const heading = document.createElement("strong");
    heading.className = "chart-tooltip-title";
    heading.textContent = point.label || dateLabel(point.date);
    tooltip.append(heading);
    const rows = [
      ["Input без кешу", tokenCount(Math.max(0, point.input - point.cached))],
      ["Cached input", tokenCount(point.cached)],
      ["Output", tokenCount(point.output)],
      ["Разом", tokenCount(point.input + point.output), "total"]
    ];
    if (!isTokens) rows.push(["Оцінка вартості", costLabel(point.cost, point.unpriced), "total"]);
    for (const [label, value, style = ""] of rows) {
      const name = document.createElement("span");
      name.textContent = label;
      const amount = document.createElement("strong");
      amount.className = style;
      amount.textContent = value;
      tooltip.append(name, amount);
    }
    tooltip.hidden = false;
    positionTooltip(clientX, clientY);
  };

  for (let tick = 0; tick <= 4; tick += 1) {
    const y = margin.top + plotHeight * (1 - tick / 4);
    svg.append(svgNode("line", { x1: margin.left, y1: y, x2: width - margin.right, y2: y, class: "grid-line" }));
    const value = scaleMax * tick / 4;
    const label = isTokens ? tokenCount(value) : money(value);
    svg.append(svgNode("text", { x: margin.left - 9, y: y + 3, "text-anchor": "end", class: "axis-label" }, label));
  }

  const slot = plotWidth / Math.max(points.length, 1);
  const barWidth = slot * .75;
  points.forEach((point, index) => {
    const x = margin.left + slot * index + (slot - barWidth) / 2;
    const label = point.label || dateLabel(point.date);
    const totalTokens = point.input + point.output;
    const accessibleLabel = `${label}; input без кешу ${tokenCount(Math.max(0, point.input - point.cached))}; кешований input ${tokenCount(point.cached)}; output ${tokenCount(point.output)}; разом ${tokenCount(totalTokens)} токенів${isTokens ? "" : `; оцінка вартості ${costLabel(point.cost, point.unpriced)}`}`;
    const group = svgNode("g", {
      class: `bar-hit${state.day === point.date ? " selected" : ""}`,
      tabindex: "0", role: "button", "aria-label": accessibleLabel
    });
    group.append(svgNode("rect", {
      x: x - (slot - barWidth) / 2, y: margin.top, width: slot, height: plotHeight, class: "bar-bg", fill: "transparent"
    }));
    if (isTokens) {
      const components = [
        { value: Math.max(0, point.input - point.cached), class: "bar-input" },
        { value: point.cached, class: "bar-cache" },
        { value: point.output, class: "bar-output" }
      ];
      let yBottom = margin.top + plotHeight;
      for (const component of components) {
        const barHeight = component.value / scaleMax * plotHeight;
        yBottom -= barHeight;
        if (barHeight > 0) group.append(svgNode("rect", {
          x, y: yBottom, width: barWidth, height: Math.max(1, barHeight), rx: Math.min(3, barWidth / 3), class: component.class
        }));
      }
    } else {
      const barHeight = point.cost / scaleMax * plotHeight;
      if (barHeight > 0) group.append(svgNode("rect", {
        x, y: margin.top + plotHeight - barHeight, width: barWidth, height: Math.max(1, barHeight), rx: Math.min(3, barWidth / 3), class: "bar-cost"
      }));
    }
    group.addEventListener("pointerenter", (event) => showTooltip(point, event.clientX, event.clientY));
    group.addEventListener("pointermove", (event) => positionTooltip(event.clientX, event.clientY));
    group.addEventListener("pointerleave", () => { tooltip.hidden = true; });
    group.addEventListener("focus", () => {
      const bounds = group.getBoundingClientRect();
      showTooltip(point, bounds.left + bounds.width / 2, bounds.top + bounds.height / 2);
    });
    group.addEventListener("blur", () => { tooltip.hidden = true; });
    const chooseDay = () => {
      state.day = point.date;
      state.modelSlice = true;
      renderDayDetails();
      renderModelRows(points);
      renderChart(points);
    };
    group.addEventListener("click", chooseDay);
    group.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); chooseDay(); }
    });
    svg.append(group);
  });

  const labelEvery = points.length <= 8 ? 1 : points.length <= 30 ? 5 : 15;
  points.forEach((point, index) => {
    if (index % labelEvery !== 0 && index !== points.length - 1) return;
    const x = margin.left + slot * index + slot / 2;
    svg.append(svgNode("text", { x, y: height - 12, "text-anchor": "middle", class: "axis-label" }, point.axisLabel || dateLabel(point.date)));
  });
  wrap.append(svg, tooltip);
  const period = isMonthly ? "місяцях" : "днях";
  byId("chart-title").textContent = isTokens ? `Токени по ${period}` : `Орієнтовна вартість по ${period}`;
  byId("chart-legend").hidden = !isTokens;
  renderPeriodComparison();
  byId("chart-caption").textContent = maxValue
    ? (isMonthly
      ? "Натисни на місяць для підсумку. * — поточний неповний місяць."
      : "Натисни на день, щоб переглянути деталі. Наведи курсор для точних значень.")
    : "За цей період ще немає токенних подій.";
}

function renderDayDetails() {
  const isMonthly = state.range === "months";
  const day = isMonthly
    ? pointsFor("months").find((item) => item.date === state.day)
    : state.data.days.find((item) => item.date === state.day);
  const container = byId("day-details");
  container.replaceChildren();
  if (!day) {
    byId("detail-date").textContent = "Оберіть день на графіку";
    byId("detail-total").textContent = "—";
    return;
  }
  const rows = isMonthly ? day.models : filteredModels(day);
  const sum = totals(rows);
  const messageCount = (state.data.activity || []).reduce((count, row) => {
    const inPeriod = isMonthly ? row.date.startsWith(day.date.slice(0, 7)) : row.date === day.date;
    if (!inPeriod || (state.model !== "all" && row.model !== state.model)) return count;
    return count + row.messages;
  }, 0);
  byId("detail-period").textContent = isMonthly ? "МІСЯЧНИЙ ЗРІЗ" : "ДЕННИЙ ЗРІЗ";
  byId("detail-date").textContent = isMonthly
    ? day.label
    : dateLabel(day.date, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  byId("detail-total").textContent = `${tokenCount(sum.input + sum.output)} токенів`;
  const details = [
    ["Input", tokenCount(sum.input), `${tokenCount(Math.max(0, sum.input - sum.cached))} без кешу`],
    ["Cached input", tokenCount(sum.cached), `${sum.input ? Math.round(sum.cached * 100 / sum.input) : 0}% від input`],
    ["Output", tokenCount(sum.output), `${tokenCount(sum.reasoning)} reasoning`],
    ["Повідомлення", numberFormat.format(messageCount), "лише від тебе"],
    ["Оцінка вартості", costLabel(sum.cost, sum.unpriced), sum.unpriced ? `Викликів без ціни: ${sum.unpriced}` : "API-equivalent"]
  ];
  for (const [label, value, hint] of details) {
    const card = document.createElement("div");
    card.className = "detail-stat";
    const title = document.createElement("span");
    title.textContent = label;
    const strong = document.createElement("strong");
    strong.textContent = value;
    const small = document.createElement("small");
    small.textContent = hint;
    card.append(title, strong, small);
    container.append(card);
  }
}

function render() {
  const points = pointsFor(state.range);
  updateMonthForecast();
  renderChart(points);
  renderModelRows(points);
  renderWeekdayHeatmap();
  renderHeatmap();
  renderDayDetails();
}

async function loadData() {
  const button = byId("refresh-button");
  button.disabled = true;
  try {
    const response = await fetch("/api/history", { cache: "no-store" });
    if (!response.ok) throw new Error(`Не вдалося прочитати статистику (${response.status}).`);
    state.data = await response.json();
    renderQuota(state.data.quota);
    state.day = state.data.end;
    state.modelSlice = false;
    const select = byId("model-filter");
    select.querySelectorAll("option:not([value='all'])").forEach((option) => option.remove());
    const modelNames = new Set([...state.data.models, ...(state.data.activity || []).filter((row) => row.messages).map((row) => row.model)]);
    for (const model of [...modelNames].sort()) {
      const option = document.createElement("option");
      option.value = model;
      option.textContent = model;
      select.append(option);
    }
    if (!modelNames.has(state.model)) state.model = "all";
    select.value = state.model;
    byId("updated-label").textContent = `Дані до ${dateLabel(state.data.end, { day: "numeric", month: "short", year: "numeric" })}`;
    render();
  } catch (error) {
    const message = document.createElement("div");
    message.className = "error-state";
    message.textContent = error.message;
    byId("chart-wrap").replaceChildren(message);
    byId("updated-label").textContent = "Помилка читання";
  } finally {
    button.disabled = false;
  }
}

document.querySelectorAll("[data-range]").forEach((button) => {
  button.addEventListener("click", () => {
    state.range = button.dataset.range === "months" ? "months" : Number(button.dataset.range);
    state.modelSlice = false;
    const points = pointsFor(state.range);
    state.day = points.length ? points[points.length - 1].date : state.data.end;
    document.querySelectorAll("[data-range]").forEach((item) => item.classList.toggle("active", item === button));
    render();
  });
});
document.querySelectorAll("[data-chart]").forEach((button) => {
  button.addEventListener("click", () => {
    state.chart = button.dataset.chart;
    document.querySelectorAll("[data-chart]").forEach((item) => item.classList.toggle("active", item === button));
    renderChart(pointsFor(state.range));
  });
});
document.querySelectorAll("[data-quota]").forEach((button) => {
  button.addEventListener("click", () => {
    state.quotaMetric = button.dataset.quota;
    document.querySelectorAll("[data-quota]").forEach((item) => {
      const active = item === button;
      item.classList.toggle("active", active);
      item.setAttribute("aria-pressed", String(active));
    });
    renderQuota(state.data?.quota);
  });
});
document.querySelectorAll("[data-model-metric]").forEach((button) => {
  button.addEventListener("click", () => {
    state.modelMetric = button.dataset.modelMetric;
    document.querySelectorAll("[data-model-metric]").forEach((item) => {
      const active = item === button;
      item.classList.toggle("active", active);
      item.setAttribute("aria-pressed", String(active));
    });
    if (state.data) renderModelRows(pointsFor(state.range));
  });
});
byId("models-period-button").addEventListener("click", () => {
  state.modelSlice = false;
  if (state.data) renderModelRows(pointsFor(state.range));
});
document.querySelectorAll("[data-activity]").forEach((button) => {
  button.addEventListener("click", () => {
    state.activityMetric = button.dataset.activity;
    document.querySelectorAll("[data-activity]").forEach((item) => item.classList.toggle("active", item.dataset.activity === state.activityMetric));
    renderWeekdayHeatmap();
    renderHeatmap();
  });
});
byId("model-filter").addEventListener("change", (event) => {
  state.model = event.target.value;
  render();
});
byId("refresh-button").addEventListener("click", loadData);

let savedThemeColor;
try { savedThemeColor = localStorage.getItem("codex-usage-theme-color"); } catch { /* Storage is optional. */ }
applyTheme(/^#[0-9a-f]{6}$/i.test(savedThemeColor || "") ? savedThemeColor : defaultThemeColor);
byId("theme-color").addEventListener("input", (event) => {
  applyTheme(event.target.value);
  try { localStorage.setItem("codex-usage-theme-color", event.target.value); } catch { /* Storage is optional. */ }
});
byId("theme-reset").addEventListener("click", () => {
  applyTheme(defaultThemeColor);
  try { localStorage.removeItem("codex-usage-theme-color"); } catch { /* Storage is optional. */ }
});

loadData();

let checkingQuota = false;
async function tickQuota() {
  if (document.hidden || !state.data) return;
  const data = state.data;
  renderQuota(data.quota);
  if (checkingQuota) return;
  checkingQuota = true;
  try {
    const response = await fetch("/api/quota");
    if (response.ok) {
      const latest = await response.json();
      if (latest && state.data === data) {
        data.quota = latest;
        renderQuota(latest);
      }
    }
  } catch { /* Retry on the next tick. */ }
  finally { checkingQuota = false; }
}
setInterval(tickQuota, 120000);
document.addEventListener("visibilitychange", tickQuota);
