/**
 * Comparisons: electric cars with combustion engines, and the years with each other.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

import { listYears, sumMonths } from "./data.js";
import { h } from "./dom.js";
import { renderTiles } from "./views.js";

const COMBUSTION_TYPES = ["petrol", "diesel", "lpg", "cng"];
const ALL_VEHICLES = "";

/**
 * Return the vehicles whose costs can be compared, the most obvious choice first.
 *
 * These are the own vehicles, those in use, and then the one that was filled last.
 */
export function listComparable(vehicles, isElectric) {
  return vehicles
    .filter(
      ({ energy_type: type, statistics }) =>
        (isElectric ? type === "electricity" : COMBUSTION_TYPES.includes(type)) &&
        statistics.cost_per_km !== null,
    )
    .sort(
      (a, b) =>
        Number(b.is_own) - Number(a.is_own) ||
        Number(a.archived) - Number(b.archived) ||
        b.statistics.last_fill.localeCompare(a.statistics.last_fill),
    );
}

/** Return the energy costs per 100 km, and what the electric car has saved so far. */
export function compareCosts(electric, combustion) {
  const [electricCost, combustionCost] = [electric, combustion].map(
    ({ statistics }) => statistics.cost_per_km * 100,
  );
  const difference = combustionCost - electricCost;
  return {
    electricCost,
    combustionCost,
    difference,
    distance: electric.statistics.distance,
    saved: (difference / 100) * electric.statistics.distance,
  };
}

/**
 * Return the sums of every year with entries, latest first.
 *
 * L, kg and kWh cannot be added, so there is one consumption for each of them.
 */
export function compareYears(vehicles) {
  const units = [...new Set(vehicles.map((vehicle) => vehicle.quantity_unit))];
  const sumYear = (group, year) =>
    sumMonths(
      group.flatMap(({ months }) => months.filter(({ month }) => month.startsWith(year))),
    );
  return listYears(vehicles).map((year) => ({
    year,
    ...sumYear(vehicles, year),
    consumption: units
      .map((unit) => {
        const sum = sumYear(
          vehicles.filter((vehicle) => vehicle.quantity_unit === unit),
          year,
        );
        return {
          unit,
          value: sum.distance ? (sum.distance_quantity / sum.distance) * 100 : null,
        };
      })
      .filter(({ value }) => value !== null),
  }));
}

/** The view with all comparisons. */
export function renderComparison(context, vehicles) {
  const { t } = context;
  if (!vehicles.some((vehicle) => vehicle.entries.length)) {
    return [h("p", { class: "empty" }, t("no_entries"))];
  }
  return [renderCosts(context, vehicles), renderYears(context, vehicles)];
}

/** What 100 km cost with an electric car and with a combustion engine. */
function renderCosts(context, vehicles) {
  const { t, format, view } = context;
  const electricCars = listComparable(vehicles, true);
  const combustionCars = listComparable(vehicles, false);
  if (!electricCars.length || !combustionCars.length) {
    return null;
  }
  const electric = findVehicle(electricCars, view.electricId) ?? electricCars[0];
  const combustion = findVehicle(combustionCars, view.combustionId) ?? combustionCars[0];
  const costs = compareCosts(electric, combustion);
  return [
    h("h2", { class: "section" }, t("electric_or_combustion")),
    (electricCars.length > 1 || combustionCars.length > 1) &&
      h(
        "div",
        { class: "columns" },
        renderVehicleSelect(context, t("electric"), electricCars, electric, "electricId"),
        renderVehicleSelect(
          context,
          t("combustion"),
          combustionCars,
          combustion,
          "combustionId",
        ),
      ),
    renderTiles([
      [electric.name, format.money(costs.electricCost)],
      [combustion.name, format.money(costs.combustionCost)],
      [t("difference"), format.money(Math.abs(costs.difference))],
      [
        t(costs.saved < 0 ? "extra_cost" : "saved", {
          distance: format.unit(costs.distance, "km"),
        }),
        format.money(Math.abs(costs.saved)),
      ],
    ]),
    h("small", {}, t("cost_comparison_note")),
  ];
}

/** Costs, distance and consumption of every year, for one vehicle or all. */
function renderYears(context, vehicles) {
  const { t, format, view } = context;
  const filled = vehicles.filter((vehicle) => vehicle.entries.length);
  const selected = findVehicle(filled, view.yearVehicleId);
  const years = compareYears(selected ? [selected] : filled);
  return [
    h("h2", { class: "section" }, t("years")),
    filled.length > 1 &&
      renderVehicleSelect(context, t("vehicle"), filled, selected, "yearVehicleId", true),
    renderTable(
      [t("year"), t("costs"), t("distance"), t("consumption_100"), t("cost_100")],
      years.map((year) => [
        year.year,
        format.money(year.energy_cost, 0),
        format.unit(year.distance, "km"),
        year.consumption.length
          ? year.consumption.map(({ unit, value }) =>
              h("div", {}, format.unit(value, unit, 1)),
            )
          : format.unit(null),
        format.money(year.cost_per_km === null ? null : year.cost_per_km * 100),
      ]),
    ),
    h("small", {}, t("years_note")),
  ];
}

/** Create a card with a table. The first column names the rows. */
function renderTable(headings, rows) {
  return h(
    "div",
    { class: "card comparison" },
    h(
      "table",
      {},
      h("thead", {}, h("tr", {}, headings.map((text) => h("th", { scope: "col" }, text)))),
      h(
        "tbody",
        {},
        rows.map(([name, ...values]) =>
          h(
            "tr",
            {},
            h("th", { scope: "row" }, name),
            values.map((value) => h("td", {}, value)),
          ),
        ),
      ),
    ),
  );
}

/** Create a select whose choice is kept in the view under the given key. */
function renderVehicleSelect(context, label, vehicles, selected, key, hasAll = false) {
  const { t, view } = context;
  return h(
    "label",
    { class: "field" },
    h("span", {}, label),
    h(
      "select",
      {
        onchange: (event) => {
          view[key] = event.target.value;
          context.render();
        },
      },
      [
        ...(hasAll ? [[ALL_VEHICLES, t("all_vehicles")]] : []),
        ...vehicles.map((vehicle) => [vehicle.vehicle_id, vehicle.name]),
      ].map(([value, name]) =>
        h("option", { value, selected: value === (selected?.vehicle_id ?? ALL_VEHICLES) }, name),
      ),
    ),
  );
}

function findVehicle(vehicles, vehicleId) {
  return vehicles.find((vehicle) => vehicle.vehicle_id === vehicleId);
}
