/**
 * The views of the page. Every function returns the content of one view.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

import { createChartCard } from "./charts.js";
import {
  SHORT_PERIODS,
  choosePeriod,
  createBuckets,
  isInBuckets,
  listPeriods,
  listShortPeriod,
  listYears,
  sortOwnFirst,
  sumMonths,
} from "./data.js";
import { h, icon, iconButton } from "./dom.js";
import { fromIsoDate, toIsoDate } from "./format.js";
import { renderMileage } from "./mileage.js";
import { renderPlaces } from "./places.js";
import { renderDueReminders } from "./reminders.js";

const TYPE_ICONS = { car_wash: "car-wash", tyre_change: "tire" };

/** List of all vehicles, the archived ones folded in below. */
export function renderVehicles(context, vehicles) {
  const { t } = context;
  const sorted = sortOwnFirst(vehicles);
  const active = sorted.filter((vehicle) => !vehicle.archived);
  const archived = sorted.filter((vehicle) => vehicle.archived);
  const own = active.filter((vehicle) => vehicle.is_own);
  const others = active.filter((vehicle) => !vehicle.is_own);
  const list = (items) =>
    h("div", { class: "grid" }, items.map((vehicle) => renderVehicleCard(context, vehicle)));
  const button = (name, label, onclick) =>
    h("button", { type: "button", onclick }, icon(name), label);
  return [
    renderSuggestions(context, active, true),
    renderDueReminders(context, active, true),
    !vehicles.length &&
      h("p", { class: "empty" }, t(context.isAdmin ? "no_vehicles" : "no_vehicles_user")),
    // The headings only help if there is something to tell apart.
    own.length > 0 && others.length > 0
      ? [
          h("h2", { class: "section" }, t("own_vehicles")),
          list(own),
          h("h2", { class: "section" }, t("other_vehicles")),
          list(others),
        ]
      : list(active),
    archived.length > 0 &&
      h(
        "details",
        {
          open: context.view.isArchiveOpen || !active.length,
          ontoggle: (event) => (context.view.isArchiveOpen = event.target.open),
        },
        h("summary", {}, t("archive", { count: archived.length })),
        list(archived),
      ),
    h(
      "div",
      { class: "actions" },
      context.isAdmin && button("plus", t("add_vehicle"), () => context.editVehicle()),
      context.isAdmin && button("import", t("import"), () => context.importFile()),
      vehicles.length > 0 && button("export", t("export_all"), () => context.exportLog()),
    ),
  ];
}

/** Charges and fills that wait for a confirmation. */
function renderSuggestions(context, vehicles, isNameShown = false) {
  const { t, format } = context;
  const rows = vehicles.flatMap((vehicle) =>
    vehicle.suggestions.map((suggestion) => {
      const levels = [suggestion.level_before, suggestion.level_after];
      const details = [
        suggestion.quantity !== null &&
          `${suggestion.is_estimated ? "≈ " : ""}${format.unit(suggestion.quantity, vehicle.quantity_unit, 1)}`,
        !levels.includes(null) && levels.map((level) => format.unit(level, "%")).join(" → "),
        suggestion.unit_price !== null &&
          format.price(suggestion.unit_price, vehicle.quantity_unit),
      ];
      return h(
        "button",
        {
          type: "button",
          class: "entry",
          onclick: () => context.confirmSuggestion(vehicle, suggestion),
        },
        icon(vehicle.energy_type === "electricity" ? "ev-station" : "gas-station"),
        h(
          "span",
          { class: "main" },
          h(
            "span",
            {},
            [isNameShown && vehicle.name, format.dateTime(new Date(suggestion.start))]
              .filter(Boolean)
              .join(" · "),
          ),
          h("small", {}, details.filter(Boolean).join(" · ")),
          suggestion.comment && h("small", {}, suggestion.comment),
        ),
        h("span", { class: "side" }, h("span", { class: "call" }, t("review"))),
      );
    }),
  );
  return (
    rows.length > 0 && [
      h("h2", { class: "section" }, t("suggestions")),
      h("div", { class: "card list" }, rows),
    ]
  );
}

function renderVehicleCard(context, vehicle) {
  const { t, format } = context;
  const { statistics } = vehicle;
  return h(
    "div",
    { class: "card vehicle" },
    context.pictures.has(vehicle.picture_hash) &&
      h("img", { src: context.pictures.get(vehicle.picture_hash), alt: "" }),
    context.link(
      `/vehicle/${vehicle.vehicle_id}`,
      {},
      h("h2", {}, vehicle.name),
      vehicle.license_plate && h("span", { class: "secondary" }, vehicle.license_plate),
      h(
        "span",
        { class: "facts" },
        h("span", {}, format.unit(statistics.odometer ?? vehicle.initial_odometer, "km")),
        h("span", {}, format.unit(statistics.average_consumption, vehicle.consumption_unit, 1)),
      ),
    ),
    iconButton(
      "plus",
      `${vehicle.name}: ${t("add_entry")}`,
      () => context.editEntry(vehicle),
      { class: "icon-button filled" },
    ),
  );
}

/** Figures of all vehicles together. Litres, kilograms and kWh stay separate. */
export function renderOverview(context, vehicles) {
  const { t, format } = context;
  if (!vehicles.length) {
    return [h("p", { class: "empty" }, t("no_vehicles"))];
  }
  const period = choosePeriod(context.view.period, vehicles);
  const buckets = createBuckets(vehicles, period, currentMonth());
  const total = sumMonths(buckets);
  const units = [...new Set(vehicles.map((vehicle) => vehicle.quantity_unit))];
  return [
    renderPeriodSelect(context, vehicles, period),
    renderTiles([
      [t("vehicles"), format.number(vehicles.length)],
      [t("energy_cost"), format.money(total.energy_cost)],
      [t("distance"), format.unit(total.distance, "km")],
      [t("cost_per_km"), format.money(total.cost_per_km, 3)],
      ...renderOtherCosts(context, total),
    ]),
    units.map((unit) => {
      const group = vehicles.filter((vehicle) => vehicle.quantity_unit === unit);
      const sum = sumMonths(createBuckets(group, period, currentMonth()));
      return [
        h("h2", { class: "section" }, unit),
        renderTiles([
          [t("quantity"), format.unit(sum.quantity, unit)],
          [t("average_price"), format.price(divide(sum.energy_cost, sum.quantity), unit)],
          [t("energy_cost"), format.money(sum.energy_cost)],
          [t("distance"), format.unit(sum.distance, "km")],
          [t("cost_per_km"), format.money(sum.cost_per_km, 3)],
        ]),
      ];
    }),
    renderBucketCharts(context, buckets),
  ];
}

/** The log of a vehicle, latest entry first. */
export function renderEntries(context, vehicle) {
  const { t, format } = context;
  const { entries, statistics } = vehicle;
  const notices = [
    renderSuggestions(context, [vehicle]),
    !vehicle.archived && renderDueReminders(context, [vehicle]),
  ];
  if (!entries.length) {
    return [notices, h("p", { class: "empty" }, t("no_entries"))];
  }
  const years = new Map();
  for (const entry of entries) {
    const year = entry.date.slice(0, 4);
    years.set(year, [...(years.get(year) ?? []), entry]);
  }
  return [
    notices,
    h(
      "p",
      { class: "summary" },
      [
        entries.length === 1
          ? t("entry_count_one")
          : t("entry_count", { count: format.number(entries.length) }),
        format.money(statistics.energy_cost),
        statistics.average_consumption !== null &&
          format.unit(statistics.average_consumption, vehicle.consumption_unit, 1),
      ]
        .filter(Boolean)
        .join(" · "),
    ),
    [...years].map(([year, items]) => [
      h("h2", { class: "section" }, year),
      h("div", { class: "card list" }, items.map((entry) => renderEntry(context, vehicle, entry))),
    ]),
  ];
}

function renderEntry(context, vehicle, entry) {
  const { t, format } = context;
  const isEnergy = entry.entry_type === "energy";
  const level = entry.level_after ?? (entry.is_full ? 100 : null);
  const details = isEnergy
    ? [
        format.unit(entry.quantity, vehicle.quantity_unit, 2),
        entry.unit_price !== null && format.price(entry.unit_price, vehicle.quantity_unit),
        // Full is the normal case, so only the exceptions are worth a word.
        level === null ? t("partial") : level < 100 && format.unit(level, "%"),
      ]
    : [t(entry.entry_type)];
  return h(
    "button",
    { type: "button", class: "entry", onclick: () => context.editEntry(vehicle, entry) },
    !isEnergy && icon(TYPE_ICONS[entry.entry_type]),
    h(
      "span",
      { class: "main" },
      h("span", {}, format.date(entry.date)),
      h("small", {}, details.filter(Boolean).join(" · ")),
      entry.comment && h("small", {}, entry.comment),
    ),
    h(
      "span",
      { class: "side" },
      h("span", {}, format.money(entry.cost)),
      entry.odometer !== null && h("small", {}, format.unit(entry.odometer, "km")),
      entry.consumption !== null &&
        h("small", {}, format.unit(entry.consumption, vehicle.consumption_unit, 1)),
    ),
  );
}

/** Figures and charts of a vehicle. */
export function renderEvaluation(context, vehicle) {
  const { t, format } = context;
  const { statistics, quantity_unit: unit } = vehicle;
  const mileage = renderMileage(context, vehicle);
  if (!vehicle.entries.length) {
    return [mileage, h("p", { class: "empty" }, t("no_entries"))];
  }
  const period = choosePeriod(context.view.period, [vehicle]);
  const buckets = createBuckets([vehicle], period, currentMonth());
  const total = sumMonths(buckets);
  const isInPeriod = ({ date }) => isInBuckets(date, buckets);
  const isShort = SHORT_PERIODS.includes(period);
  const prices = vehicle.entries
    .filter((entry) => entry.unit_price !== null && isInPeriod(entry))
    .map((entry) => createTimePoint(context, entry.date, entry.unit_price, isShort))
    .reverse();
  const trend = vehicle.consumption_trend
    .filter(isInPeriod)
    .map(({ date, value }) => createTimePoint(context, date, value, isShort));
  const wholeLog = [
    mileage,
    h("h2", { class: "section" }, t("whole_log")),
    renderTiles([
      [
        t("consumption_average"),
        format.unit(statistics.average_consumption, vehicle.consumption_unit, 1),
      ],
      [
        t("consumption_recent"),
        format.unit(statistics.recent_consumption, vehicle.consumption_unit, 1),
      ],
      [
        t("distance_per_unit", { unit }),
        format.unit(divide(100, statistics.average_consumption), "km", 1),
      ],
      [
        t("distance_per_unit", { unit: format.currency }),
        format.unit(divide(1, statistics.cost_per_km), "km", 1),
      ],
    ]),
    renderPeriodSelect(context, [vehicle], period),
  ];
  if (!vehicle.entries.some(isInPeriod)) {
    return [wholeLog, h("p", { class: "empty" }, t("no_data"))];
  }
  return [
    wholeLog,
    renderTiles([
      [t("energy_cost"), format.money(total.energy_cost)],
      [t("distance"), format.unit(total.distance, "km")],
      [t("quantity"), format.unit(total.quantity, unit)],
      [t("average_price"), format.price(divide(total.energy_cost, total.quantity), unit)],
      [t("cost_per_km"), format.money(total.cost_per_km, 3)],
      ...renderOtherCosts(context, total),
    ]),
    renderPlaces(context, [vehicle], isInPeriod),
    renderBucketCharts(context, buckets, [
      createChartCard(
        {
          title: `${t("price")} (${format.currency}/${unit})`,
          type: "line",
          points: prices,
          format: (value) => format.price(value, unit),
          formatTick: (value, digits) => format.number(value, digits),
        },
        t,
      ),
      createChartCard(
        {
          title: `${t("consumption")} (${vehicle.consumption_unit})`,
          type: "line",
          points: trend,
          format: (value) => format.unit(value, vehicle.consumption_unit, 1),
          formatTick: (value, digits) => format.number(value, digits),
          note: vehicle.energy_type === "electricity" && t("electric_note"),
        },
        t,
      ),
    ]),
  ];
}

/** Charts that show one bar per month or year, followed by other charts. */
function renderBucketCharts(context, buckets, otherCharts = []) {
  const { t, format } = context;
  const createChart = (title, key, formatValue) =>
    createChartCard(
      {
        title,
        type: "bar",
        points: buckets.map((bucket) => ({
          label: bucket.isYear ? bucket.key : format.month(bucket.key),
          tick: bucket.isYear ? bucket.key : format.month(bucket.key, "short"),
          // Nothing driven or paid is no value, so the table stays short.
          value: bucket[key] || null,
        })),
        format: formatValue,
        formatTick: (value, digits) => format.number(value, digits),
      },
      t,
    );
  return h(
    "div",
    { class: "grid charts" },
    // A single bar would only repeat the figures above.
    buckets.length > 1 && [
      createChart(`${t("energy_cost")} (${format.currency})`, "energy_cost", (value) =>
        format.money(value),
      ),
      createChart(`${t("distance")} (km)`, "distance", (value) => format.unit(value, "km")),
      createChart(`${t("cost_per_km")} (${format.currency})`, "cost_per_km", (value) =>
        format.money(value, 3),
      ),
    ],
    otherCharts,
  );
}

function renderPeriodSelect(context, vehicles, period) {
  const { t, format, view } = context;
  const describe = (value) => {
    const months = SHORT_PERIODS.includes(value)
      ? listShortPeriod(value, currentMonth())
      : [];
    const names = [...new Set([months[0], months.at(-1)])]
      .filter(Boolean)
      .map((month) => format.month(month, "short"));
    return t(`period_${value}`, { months: names.join("–") });
  };
  return h(
    "label",
    { class: "period" },
    h("span", {}, t("period")),
    h(
      "select",
      {
        onchange: (event) => {
          view.period = event.target.value;
          context.render();
        },
      },
      [
        ...listPeriods(vehicles).map((value) => [value, describe(value)]),
        ...listYears(vehicles).map((year) => [year, year]),
      ].map(([value, label]) => h("option", { value, selected: value === period }, label)),
    ),
  );
}

/** Wash and tyres are no energy costs, so they get their own figures. */
function renderOtherCosts({ t, format }, sum) {
  return ["car_wash_cost", "tyre_change_cost"]
    .filter((key) => sum[key])
    .map((key) => [t(key), format.money(sum[key])]);
}

/** Create a card with figures, each with a label. */
export function renderTiles(tiles) {
  return h(
    "dl",
    { class: "card tiles" },
    tiles.map(([label, value]) => h("div", {}, h("dt", {}, label), h("dd", {}, value))),
  );
}

function createTimePoint({ format }, date, value, isShort) {
  return {
    label: format.date(date),
    // Within a few months the days matter, over years they do not fit.
    tick: isShort ? format.day(date) : `${format.month(date, "short")} ${date.slice(2, 4)}`,
    time: fromIsoDate(date).getTime(),
    value,
  };
}

function currentMonth() {
  return toIsoDate(new Date()).slice(0, 7);
}

function divide(dividend, divisor) {
  return divisor ? dividend / divisor : null;
}
