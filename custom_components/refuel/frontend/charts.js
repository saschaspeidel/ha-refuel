/**
 * Bar and line charts as SVG.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

import { h, iconButton, svg } from "./dom.js";

const HEIGHT = 200;
const MARGIN = { top: 12, right: 12, bottom: 24, left: 8 };
const TICK_GAP = 8;
const MAX_BAR_WIDTH = 24;
// More markers than this would touch each other on a phone.
const MAX_MARKERS = 30;

/**
 * Create a card with a chart that can also be shown as a table.
 *
 * @param {object} chart
 * @param {string} chart.title
 * @param {"bar"|"line"} chart.type
 * @param {{label: string, tick: string, value: number|null, time?: number}[]}
 *   chart.points Lines are placed by time, bars next to each other.
 * @param {(value: number) => string} chart.format Format of the values.
 * @param {(value: number, digits: number) => string} chart.formatTick
 * @param {string} [chart.note]
 * @param {(key: string) => string} t
 */
export function createChartCard(chart, t) {
  const hasData = chart.points.some(({ value }) => value !== null);
  const body = h("div", {}, hasData ? createChart(chart) : h("p", {}, t("no_data")));
  let isTable = false;
  const toggle = iconButton("table", t("show_table"), () => {
    isTable = !isTable;
    const label = t(isTable ? "show_chart" : "show_table");
    toggle.firstChild.setAttribute("icon", isTable ? "mdi:chart-bar" : "mdi:table");
    toggle.title = label;
    toggle.setAttribute("aria-label", label);
    body.replaceChildren(isTable ? createTable(chart, t) : createChart(chart));
  });
  return h(
    "section",
    { class: "card chart-card" },
    h("header", {}, h("h2", {}, chart.title), hasData && toggle),
    chart.note && h("p", { class: "secondary" }, chart.note),
    body,
  );
}

function createTable(chart, t) {
  return h(
    "table",
    {},
    h("thead", {}, h("tr", {}, h("th", {}, t("date")), h("th", {}, t("value")))),
    h(
      "tbody",
      {},
      chart.points
        .filter(({ value }) => value !== null)
        .map(({ label, value }) =>
          h("tr", {}, h("td", {}, label), h("td", {}, chart.format(value))),
        )
        .reverse(),
    ),
  );
}

/** Create a chart that always has the width of its container. */
function createChart(chart) {
  const tooltip = h("div", { class: "tooltip", hidden: true });
  const container = h("div", { class: "chart" }, tooltip);
  let width = 0;
  new ResizeObserver(([{ contentRect }]) => {
    if (contentRect.width && contentRect.width !== width) {
      width = contentRect.width;
      container.querySelector("svg")?.remove();
      container.prepend(drawChart(chart, width, tooltip));
    }
  }).observe(container);
  return container;
}

function drawChart(chart, width, tooltip) {
  const { points, type } = chart;
  const values = points.map(({ value }) => value).filter((value) => value !== null);
  const scale = createScale(Math.min(...values), Math.max(...values), type === "bar");
  const tickLabels = scale.ticks.map((tick) => chart.formatTick(tick, scale.digits));
  // Estimated, because text can only be measured after it has been drawn.
  const labelWidth = Math.max(...tickLabels.map((label) => label.length)) * 6.5;
  const left = MARGIN.left + labelWidth + TICK_GAP;
  const right = width - MARGIN.right;
  const bottom = HEIGHT - MARGIN.bottom;
  const y = (value) =>
    bottom - ((value - scale.min) / (scale.max - scale.min)) * (bottom - MARGIN.top);
  const x = createPositions(points, type, left, right);

  const marks = type === "bar" ? drawBars(points, x, y, right - left) : drawLine(points, x, y);
  const crosshair = svg("line", {
    class: "crosshair",
    y1: MARGIN.top,
    y2: bottom,
    visibility: "hidden",
  });
  const root = svg(
    "svg",
    {
      width,
      height: HEIGHT,
      viewBox: `0 0 ${width} ${HEIGHT}`,
      role: "img",
      tabindex: 0,
      "aria-label": chart.title,
    },
    scale.ticks.map((tick, index) => [
      svg("line", {
        class: tick === 0 ? "baseline" : "grid-line",
        x1: left,
        x2: right,
        y1: y(tick),
        y2: y(tick),
      }),
      svg(
        "text",
        { x: left - TICK_GAP, y: y(tick) + 4, "text-anchor": "end" },
        tickLabels[index],
      ),
    ]),
    drawAxis(points, x, left, right),
    type === "line" && crosshair,
    marks.nodes,
  );

  const select = (index) => {
    marks.byIndex.forEach((mark) => mark.classList.remove("active"));
    tooltip.hidden = index === null;
    crosshair.setAttribute("visibility", index === null ? "hidden" : "visible");
    if (index === null) {
      return;
    }
    const { label, value } = points[index];
    marks.byIndex.get(index)?.classList.add("active");
    crosshair.setAttribute("x1", x[index]);
    crosshair.setAttribute("x2", x[index]);
    tooltip.replaceChildren(
      h("strong", {}, value === null ? "–" : chart.format(value)),
      h("span", {}, label),
    );
    // Keep the tooltip inside the chart.
    const half = tooltip.offsetWidth / 2;
    tooltip.style.left = `${Math.min(Math.max(x[index], half), width - half)}px`;
  };
  addSelection(root, points, x, type, select);
  return root;
}

/** Call select with the point under the pointer or chosen with the arrow keys. */
function addSelection(root, points, x, type, select) {
  // Lines have no gaps to point at, a bar without a value says so.
  const selectable = [...points.keys()].filter(
    (index) => type === "bar" || points[index].value !== null,
  );
  let current = null;
  const change = (index) => {
    current = index;
    select(index);
  };
  const onPointer = (event) => {
    const position = event.clientX - root.getBoundingClientRect().left;
    change(
      selectable.reduce((best, index) =>
        Math.abs(x[index] - position) < Math.abs(x[best] - position) ? index : best,
      ),
    );
  };
  root.addEventListener("pointermove", onPointer);
  root.addEventListener("pointerdown", onPointer);
  root.addEventListener("pointerleave", (event) => {
    // After a tap the tooltip stays until something else is tapped.
    if (event.pointerType === "mouse") {
      change(null);
    }
  });
  root.addEventListener("blur", () => change(null));
  root.addEventListener("keydown", (event) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step) {
      return;
    }
    event.preventDefault();
    const position = current === null ? selectable.length : selectable.indexOf(current);
    change(selectable[Math.min(Math.max(position + step, 0), selectable.length - 1)]);
  });
}

function drawBars(points, x, y, plotWidth) {
  const slot = plotWidth / points.length;
  const barWidth = Math.min(MAX_BAR_WIDTH, slot - 2);
  const byIndex = new Map();
  points.forEach(({ value }, index) => {
    if (!value) {
      return;
    }
    const top = y(value);
    const height = y(0) - top;
    const radius = Math.min(4, height, barWidth / 2);
    const start = x[index] - barWidth / 2;
    byIndex.set(
      index,
      svg("path", {
        class: "column",
        // Only the corners at the end of the data are round.
        d:
          `M${start},${y(0)}v${radius - height}q0,${-radius} ${radius},${-radius}` +
          `h${barWidth - 2 * radius}q${radius},0 ${radius},${radius}v${height - radius}z`,
      }),
    );
  });
  return { nodes: [...byIndex.values()], byIndex };
}

function drawLine(points, x, y) {
  const byIndex = new Map();
  const known = [...points.keys()].filter((index) => points[index].value !== null);
  const path = known.map((index) => `${x[index]},${y(points[index].value)}`).join("L");
  for (const index of known) {
    const isVisible = known.length <= MAX_MARKERS || index === known.at(-1);
    byIndex.set(
      index,
      svg("circle", {
        class: isVisible ? "dot" : "dot on-demand",
        cx: x[index],
        cy: y(points[index].value),
        r: 4,
      }),
    );
  }
  return { nodes: [svg("path", { class: "line", d: `M${path}` }), ...byIndex.values()], byIndex };
}

/** Return the horizontal position of every point. */
function createPositions(points, type, left, right) {
  if (type === "bar") {
    const slot = (right - left) / points.length;
    return points.map((_, index) => left + slot * (index + 0.5));
  }
  const times = points.map(({ time }) => time);
  const first = Math.min(...times);
  const span = Math.max(...times) - first;
  // Leave room for the markers at both ends.
  const start = left + 6;
  const end = right - 6;
  return times.map((time) =>
    span ? start + ((time - first) / span) * (end - start) : (start + end) / 2,
  );
}

/** Draw as many labels below the axis as fit next to each other. */
function drawAxis(points, x, left, right) {
  const labels = [];
  let lastEnd = -Infinity;
  let lastTick = null;
  points.forEach(({ tick }, index) => {
    const half = (tick.length * 6.5) / 2;
    const position = Math.min(Math.max(x[index], left + half), right - half);
    if (tick === lastTick || position - half < lastEnd + 6) {
      return;
    }
    lastEnd = position + half;
    lastTick = tick;
    labels.push(svg("text", { x: position, y: HEIGHT - 6, "text-anchor": "middle" }, tick));
  });
  return labels;
}

/** Return a range with round numbers around the values. */
export function createScale(min, max, fromZero) {
  let low = fromZero ? 0 : min;
  let high = max;
  if (high <= low) {
    // A single value, or only zeros.
    const padding = Math.abs(high) * 0.1 || 1;
    low = fromZero ? 0 : Math.max(low - padding, 0);
    high += padding;
  }
  const rough = (high - low) / 3;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].find((factor) => factor * power >= rough) * power;
  const first = Math.floor(low / step + 1e-9);
  const last = Math.ceil(high / step - 1e-9);
  const digits = Math.max(0, -Math.floor(Math.log10(step) + 1e-9));
  const ticks = Array.from({ length: last - first + 1 }, (_, index) =>
    Number(((first + index) * step).toFixed(digits)),
  );
  return { min: ticks[0], max: ticks.at(-1), ticks, digits };
}
