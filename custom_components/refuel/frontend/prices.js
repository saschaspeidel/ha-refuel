/**
 * Current prices of the filling stations, and what they were in the last days.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

import { createChartCard } from "./charts.js";
import { createSegments } from "./dialog.js";
import { h, icon } from "./dom.js";
import { renderTiles } from "./views.js";

const UNIT = "L";
const HOUR = 3_600_000;
const HISTORY_DAYS = 7;
// An hour is only typical if it was a good one on several days.
const MIN_DAYS = 3;
// Smaller differences are not worth waiting for.
const MIN_ADVANTAGE = 0.01;

/** Return the fuels that at least one station has a price sensor for. */
export function listFuels(stations) {
  return ["petrol", "diesel"].filter((fuel) =>
    stations.some((station) => station.price_entities[fuel]),
  );
}

/** Return the chosen fuel, or the one that the vehicles of the user need. */
export function chooseFuel(chosen, stations, vehicles) {
  const fuels = listFuels(stations);
  if (fuels.includes(chosen)) {
    return chosen;
  }
  const active = vehicles.filter((vehicle) => !vehicle.archived);
  const needed = [...active.filter((vehicle) => vehicle.is_own), ...active].find((vehicle) =>
    fuels.includes(vehicle.energy_type),
  );
  return needed?.energy_type ?? fuels[0] ?? null;
}

/** Return the price that a state stands for, or null, for example if it is closed. */
export function parsePrice(state) {
  const price = Number.parseFloat(state);
  return price > 0 ? price : null;
}

/** Return the stations with their price, the cheapest first and those without last. */
export function comparePrices(stations, fuel, states) {
  return stations
    .filter((station) => station.price_entities[fuel])
    .map((station) => ({
      station,
      price: parsePrice(states[station.price_entities[fuel]]?.state),
    }))
    .sort(
      (a, b) =>
        (a.price ?? Infinity) - (b.price ?? Infinity) ||
        a.station.name.localeCompare(b.station.name),
    );
}

/** Load the prices of the last days. */
export async function loadHistory(callWS, entityIds) {
  const end = Date.now();
  const start = end - HISTORY_DAYS * 24 * HOUR;
  const history = await callWS({
    type: "history/history_during_period",
    start_time: new Date(start).toISOString(),
    entity_ids: entityIds,
    minimal_response: true,
    no_attributes: true,
  });
  return createLowestPrices(Object.values(history), start, end);
}

/**
 * Return the lowest price of all stations at every full hour, and now.
 *
 * @param {{s: string, lu: number}[][]} histories Changes of every sensor, oldest
 *   first. A price is valid until the next change.
 * @returns {{time: number, value: number}[]} Hours without any price are left out.
 */
export function createLowestPrices(histories, start, end) {
  const times = [];
  for (let time = Math.ceil(start / HOUR) * HOUR; time < end; time += HOUR) {
    times.push(time);
  }
  times.push(end);
  return times
    .map((time) => {
      const prices = histories
        .map((changes) => parsePrice(changes.findLast(({ lu }) => lu * 1000 <= time)?.s))
        .filter((price) => price !== null);
      return { time, value: prices.length ? Math.min(...prices) : null };
    })
    .filter(({ value }) => value !== null);
}

/**
 * Return the hour of the day at which it was usually cheapest, or null.
 *
 * Every price is compared with the average of its day, because the prices of the
 * whole week can rise or fall.
 */
export function findCheapHour(points) {
  const days = new Map();
  for (const point of points) {
    const key = new Date(point.time).toDateString();
    days.set(key, [...(days.get(key) ?? []), point]);
  }
  const differences = new Map();
  for (const day of days.values()) {
    const average = day.reduce((sum, { value }) => sum + value, 0) / day.length;
    for (const { time, value } of day) {
      const date = new Date(time);
      if (date.getMinutes() === 0) {
        const hour = date.getHours();
        differences.set(hour, [...(differences.get(hour) ?? []), value - average]);
      }
    }
  }
  const typical = [...differences]
    .filter(([, values]) => values.length >= MIN_DAYS)
    .map(([hour, values]) => ({
      hour,
      difference: values.reduce((sum, value) => sum + value, 0) / values.length,
    }))
    .sort((a, b) => a.difference - b.difference);
  return typical.length && typical[0].difference <= -MIN_ADVANTAGE ? typical[0].hour : null;
}

/**
 * The view with the prices.
 *
 * @param {object} context
 * @param {object[]} stations
 * @param {string|null} fuel
 * @param {{time: number, value: number}[]|null} history null while it is loading, or
 *   if Home Assistant does not record it.
 */
export function renderPrices(context, stations, fuel, history) {
  const { t, isAdmin, view } = context;
  const actions =
    isAdmin &&
    h(
      "div",
      { class: "actions" },
      h(
        "button",
        { type: "button", onclick: () => context.editStation() },
        icon("plus"),
        t("add_station"),
      ),
    );
  if (fuel === null) {
    return [h("p", { class: "empty" }, t(isAdmin ? "no_prices" : "no_prices_user")), actions];
  }
  const fuels = listFuels(stations);
  const rows = comparePrices(stations, fuel, context.hass.states);
  const lowest = rows[0].price;
  const isComparable = rows.filter(({ price }) => price !== null).length > 1;
  const sources = new Set(
    rows.map(
      ({ station }) =>
        context.hass.states[station.price_entities[fuel]]?.attributes.attribution,
    ),
  );
  return [
    fuels.length > 1 &&
      createSegments(
        "fuel",
        fuels.map((value) => [value, t(value)]),
        fuel,
        (value) => {
          view.fuel = value;
          context.render();
        },
      ),
    h(
      "div",
      { class: "card list" },
      rows.map((row) => renderStation(context, row, lowest, isComparable)),
    ),
    history?.length > 1 && renderHistory(context, history),
    actions,
    [...sources].filter(Boolean).map((source) => h("small", {}, source)),
  ];
}

function renderStation(context, { station, price }, lowest, isComparable) {
  const { t, format, isAdmin } = context;
  const isLowest = price !== null && price === lowest;
  return h(
    isAdmin ? "button" : "div",
    {
      class: "entry",
      ...(isAdmin && {
        type: "button",
        onclick: () => context.editStation(station.station_id),
      }),
    },
    icon("gas-station"),
    h(
      "span",
      { class: "main" },
      h("span", {}, station.name),
      isLowest && isComparable && h("small", {}, t("cheapest")),
    ),
    h(
      "span",
      { class: "side" },
      h("span", { class: "price" }, price === null ? t("no_price") : format.price(price, UNIT)),
      price !== null && !isLowest && h("small", {}, `+${format.money(price - lowest, 3)}`),
    ),
  );
}

function renderHistory({ t, format }, history) {
  const values = history.map(({ value }) => value);
  const hour = findCheapHour(history);
  return [
    h("h2", { class: "section" }, t("last_days", { count: HISTORY_DAYS })),
    renderTiles([
      [t("lowest_price"), format.price(Math.min(...values), UNIT)],
      [t("highest_price"), format.price(Math.max(...values), UNIT)],
      hour !== null && [
        t("cheap_hour"),
        t("around", { time: format.time(new Date(2000, 0, 1, hour)) }),
      ],
    ].filter(Boolean)),
    createChartCard(
      {
        title: `${t("price")} (${format.currency}/${UNIT})`,
        type: "line",
        points: history.map(({ time, value }) => ({
          label: format.dateTime(new Date(time)),
          tick: format.weekday(new Date(time)),
          time,
          value,
        })),
        format: (value) => format.price(value, UNIT),
        formatTick: (value, digits) => format.number(value, digits),
      },
      t,
    ),
  ];
}
