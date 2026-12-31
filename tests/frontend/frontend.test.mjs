/** Tests of the parts of the page that work without a browser. */

import assert from "node:assert/strict";
import { test } from "node:test";
import { setImmediate } from "node:timers/promises";

import { createScale } from "../../custom_components/refuel/frontend/charts.js";
import {
  compareCosts,
  compareYears,
  listComparable,
} from "../../custom_components/refuel/frontend/comparison.js";
import {
  choosePeriod,
  createBuckets,
  findOdometerConflict,
  sortOwnFirst,
  sumMonths,
} from "../../custom_components/refuel/frontend/data.js";
import { createEntryValues } from "../../custom_components/refuel/frontend/entry-dialog.js";
import { findEntities } from "../../custom_components/refuel/frontend/flow-dialog.js";
import { Formatter, parseNumber } from "../../custom_components/refuel/frontend/format.js";
import {
  chooseFuel,
  comparePrices,
  createLowestPrices,
  findCheapHour,
} from "../../custom_components/refuel/frontend/prices.js";
import { describePlan } from "../../custom_components/refuel/frontend/mileage.js";
import {
  createAssignment,
  groupByPrice,
  guessPlace,
  sumPlaces,
} from "../../custom_components/refuel/frontend/places.js";
import { subscribeLog } from "../../custom_components/refuel/frontend/log-subscription.js";
import {
  describeLastEntry,
  findVehicleId,
} from "../../custom_components/refuel/frontend/refuel-card.js";
import { TRANSLATIONS, createTranslate } from "../../custom_components/refuel/frontend/strings.js";
import { sortReminders } from "../../custom_components/refuel/frontend/reminders.js";

const createMonth = (month, distance) => ({
  month,
  distance,
  quantity: 10,
  energy_cost: 20,
  distance_cost: 20,
  distance_quantity: 10,
  car_wash_cost: 0,
  tyre_change_cost: 0,
});

test("numbers are read with comma and point", () => {
  for (const [text, expected] of [
    ["", null],
    ["1,799", 1.799],
    ["1.799", 1.799],
    ["1.234,5", 1234.5],
    ["1,234.5", 1234.5],
    ["1.234.567", 1234567],
    ["12 345", 12345],
    ["0", 0],
  ]) {
    assert.equal(parseNumber(text), expected, text);
  }
  for (const text of ["abc", "-5", "1,2,3", "12.34,5", "5 km", "1e5"]) {
    assert.ok(Number.isNaN(parseNumber(text)), text);
  }
});

test("odometer readings can have thousands separators", () => {
  assert.equal(parseNumber("12.345", true), 12345);
  assert.equal(parseNumber("12,5", true), 12.5);
});

test("numbers and dates follow the user profile", () => {
  const create = (locale) => new Formatter({ language: "de", ...locale }, "EUR");
  const german = create({ number_format: "language", date_format: "language" });
  assert.equal(german.number(1234.5, 1), "1.234,5");
  assert.equal(german.input(1234.5), "1234,5");
  assert.equal(german.date("2026-05-04"), "04.05.2026");
  assert.equal(german.unit(null, "km"), "–");
  const other = create({ number_format: "comma_decimal", date_format: "YMD" });
  assert.equal(other.number(1234.5, 1), "1,234.5");
  assert.equal(other.date("2026-05-04"), "2026.05.04");
});

test("what is written into a field can be read again", () => {
  for (const number_format of ["comma_decimal", "decimal_comma", "space_comma", "none"]) {
    const format = new Formatter({ language: "de", number_format }, "EUR");
    assert.equal(parseNumber(format.input(12345.678)), 12345.678);
    assert.equal(parseNumber(format.input(12345), true), 12345);
  }
});

test("bars cover months without entries", () => {
  const vehicle = { months: [createMonth("2025-12", 100), createMonth("2026-02", 300)] };
  const recent = createBuckets([vehicle], "recent", "2026-03");
  assert.equal(recent.length, 12);
  assert.equal(recent[0].key, "2025-04");
  assert.equal(recent.at(-1).key, "2026-03");
  assert.equal(sumMonths(recent).distance, 400);
  assert.equal(sumMonths(recent).cost_per_km, 0.1);

  const year = createBuckets([vehicle], "2026", "2026-03");
  assert.deepEqual([year[0].key, year.at(-1).key], ["2026-01", "2026-12"]);
  assert.equal(sumMonths(year).distance, 300);
  const years = createBuckets([vehicle], "all", "2026-03");
  assert.deepEqual(years.map(({ key }) => key), ["2025", "2026"]);
});

test("short periods follow the calendar", () => {
  const vehicle = { months: [createMonth("2025-11", 100), createMonth("2025-12", 300)] };
  const listKeys = (period, currentMonth) =>
    createBuckets([vehicle], period, currentMonth).map(({ key }) => key);
  assert.deepEqual(listKeys("this_month", "2026-12"), ["2026-12"]);
  assert.deepEqual(listKeys("month", "2026-12"), ["2026-11"]);
  assert.deepEqual(listKeys("month", "2026-01"), ["2025-12"]);
  assert.deepEqual(listKeys("quarter", "2026-12"), ["2026-07", "2026-08", "2026-09"]);
  for (const month of ["2026-01", "2026-03"]) {
    assert.deepEqual(listKeys("quarter", month), ["2025-10", "2025-11", "2025-12"]);
  }
  assert.equal(sumMonths(createBuckets([vehicle], "quarter", "2026-02")).distance, 400);
});

test("a period that a vehicle does not have is not used", () => {
  const vehicle = { months: [createMonth("2025-11", 100)] };
  assert.equal(choosePeriod("2025", [vehicle]), "2025");
  assert.equal(choosePeriod("2019", [vehicle]), "recent");
  assert.equal(choosePeriod("month", [vehicle]), "month");
  assert.equal(choosePeriod("month", [{ ...vehicle, archived: true }]), "recent");
});

test("the last months of an archived vehicle end with its log", () => {
  const vehicle = { archived: true, months: [createMonth("2019-01", 100)] };
  const buckets = createBuckets([vehicle], "recent", "2026-03");
  assert.deepEqual([buckets[0].key, buckets.at(-1).key], ["2018-02", "2019-01"]);
});

test("the own vehicles come first and keep their order", () => {
  const vehicles = [["a", false], ["b", true], ["c", false], ["d", true]].map(
    ([name, is_own]) => ({ name, is_own }),
  );
  assert.equal(sortOwnFirst(vehicles).map(({ name }) => name).join(""), "bdac");
});

test("odometer readings that contradict the date are found", () => {
  const entries = [
    { entry_id: "b", date: "2026-02-01", odometer: 200 },
    { entry_id: "w", date: "2026-01-15", odometer: null },
    { entry_id: "a", date: "2026-01-01", odometer: 100 },
  ];
  assert.equal(findOdometerConflict(entries, "2026-01-10", 150), null);
  assert.equal(findOdometerConflict(entries, "2026-01-10", 250).entry_id, "b");
  assert.equal(findOdometerConflict(entries, "2026-03-01", 150).entry_id, "b");
  assert.equal(findOdometerConflict(entries, "2026-03-01", 150, "b"), null);
});

test("axes have round numbers that include all values", () => {
  for (const [min, max, fromZero] of [
    [0, 0, true],
    [0.38, 0.63, false],
    [5, 5, false],
    [3, 2834, true],
    [0, 0.0871, true],
    [6.1, 8.9, false],
  ]) {
    const scale = createScale(min, max, fromZero);
    assert.ok(scale.min <= min && scale.max >= max && scale.max > scale.min);
    assert.ok(scale.ticks.length >= 2 && scale.ticks.length <= 6, String(scale.ticks));
  }
});

test("both languages have the same texts with the same placeholders", () => {
  const { en, de } = TRANSLATIONS;
  assert.deepEqual(Object.keys(de), Object.keys(en));
  const placeholders = (text) => (text.match(/\{\w+\}/g) ?? []).sort();
  for (const key of Object.keys(en)) {
    assert.deepEqual(placeholders(de[key]), placeholders(en[key]), key);
  }
});

test("a suggestion fills in what is known", () => {
  const suggestion = {
    start: "2026-05-01T12:00:00+00:00",
    odometer: 1000,
    quantity: 10.5,
    unit_price: 0.38,
    level_after: 100,
    comment: null,
  };
  const values = createEntryValues(suggestion, true);
  assert.equal(values.date, "2026-05-01");
  assert.equal(values.cost, 3.99);
  assert.ok(values.is_full);
  assert.equal(createEntryValues({ ...suggestion, unit_price: null }, true).cost, null);
  const unknown = { ...suggestion, level_after: null };
  assert.ok(!createEntryValues(unknown, true).is_full);
  assert.ok(createEntryValues(unknown, false).is_full);
});

test("stations are compared by price, those without one come last", () => {
  const createStation = (name) => ({ name, price_entities: { petrol: name } });
  const stations = [..."abc"].map(createStation);
  stations.push({ name: "d", price_entities: { diesel: "d" } });
  const states = { a: { state: "unavailable" }, b: { state: "1.8" }, c: { state: "1.7" } };
  const rows = comparePrices(stations, "petrol", states);
  assert.deepEqual(rows.map(({ station }) => station.name), ["c", "b", "a"]);
  assert.equal(rows.at(-1).price, null);

  const vehicle = (energy_type, is_own, archived = false) => ({ energy_type, is_own, archived });
  const vehicles = [vehicle("petrol", false), vehicle("diesel", true), vehicle("petrol", true, true)];
  assert.equal(chooseFuel(null, stations, vehicles), "diesel");
  assert.equal(chooseFuel("petrol", stations, vehicles), "petrol");
  assert.equal(chooseFuel(null, stations, [vehicle("electricity", true)]), "petrol");
  assert.equal(chooseFuel("petrol", [], vehicles), null);
});

test("the lowest price of every hour ignores closed stations", () => {
  const hour = 3600;
  const histories = [
    [{ s: "1.9", lu: 0 }, { s: "1.7", lu: 1.5 * hour }, { s: "unavailable", lu: 2.5 * hour }],
    [{ s: "1.8", lu: 0.5 * hour }],
  ];
  assert.deepEqual(
    createLowestPrices(histories, 0, 3.5 * hour * 1000).map(({ value }) => value),
    [1.9, 1.8, 1.7, 1.8, 1.8],
  );
  assert.deepEqual(createLowestPrices([], 0, hour * 1000), []);
});

test("the cheap hour does not depend on the trend of the week", () => {
  const createWeek = (days, advantage) =>
    Array.from({ length: days * 24 }, (_, index) => ({
      time: new Date(2026, 4, 1, index).getTime(),
      value: 2 - Math.floor(index / 24) * 0.05 - (index % 24 === 19 ? advantage : 0),
    }));
  assert.equal(findCheapHour(createWeek(7, 0.05)), 19);
  assert.equal(findCheapHour(createWeek(2, 0.05)), null);
  assert.equal(findCheapHour(createWeek(7, 0.001)), null);
});

test("costs of an electric car are compared with a combustion engine", () => {
  const create = (name, energy_type, cost_per_km, last_fill, values = {}) => ({
    name,
    energy_type,
    is_own: false,
    archived: false,
    statistics: { cost_per_km, last_fill, distance: 5000 },
    ...values,
  });
  const vehicles = [
    create("old", "diesel", 0.1, "2020-01-01", { archived: true }),
    create("new", "petrol", 0.12, "2026-02-01"),
    create("own", "petrol", 0.12, "2026-01-01", { is_own: true }),
    create("empty", "petrol", null, null),
    create("hydrogen", "hydrogen", 0.1, "2026-01-01"),
    create("electric", "electricity", 0.07, "2026-01-01"),
  ];
  const names = (isElectric) => listComparable(vehicles, isElectric).map(({ name }) => name);
  assert.deepEqual(names(false), ["own", "new", "old"]);
  assert.deepEqual(names(true), ["electric"]);

  const costs = compareCosts(vehicles[5], vehicles[1]);
  assert.equal(costs.electricCost.toFixed(2), "7.00");
  assert.equal(costs.difference.toFixed(2), "5.00");
  assert.equal(costs.saved.toFixed(2), "250.00");
  assert.ok(compareCosts(vehicles[1], vehicles[5]).saved < 0);
});

test("years add up all vehicles, but keep the units apart", () => {
  const vehicles = [
    { quantity_unit: "L", months: [createMonth("2024-12", 100), createMonth("2026-01", 200)] },
    { quantity_unit: "kWh", months: [createMonth("2026-02", 50), createMonth("2026-03", 0)] },
  ];
  const years = compareYears(vehicles);
  assert.deepEqual(years.map(({ year }) => year), ["2026", "2024"]);
  assert.equal(years[0].distance, 250);
  assert.equal(years[0].energy_cost, 60);
  assert.deepEqual(years[0].consumption, [
    { unit: "L", value: 5 },
    { unit: "kWh", value: 40 },
  ]);
  assert.deepEqual(years[1].consumption, [{ unit: "L", value: 10 }]);
});

const createCharge = (entry_id, unit_price, is_home, quantity = 10) => ({
  entry_id,
  unit_price,
  is_home,
  quantity,
  cost: quantity * (unit_price ?? 0.3),
});

test("charges at home and elsewhere are added up", () => {
  const [home, away] = sumPlaces([
    createCharge("a", 0.3, true, 30),
    createCharge("b", 0.6, false),
  ]);
  assert.deepEqual([home.share, home.cost, home.price], [75, 9, 0.3]);
  assert.deepEqual([away.share, away.cost, away.price], [25, 6, 0.6]);
});

test("the most frequent price is suggested as the one at home", () => {
  const groups = groupByPrice([
    createCharge("a", 0.6, null),
    createCharge("b", 0.3, null),
    // Without a price it is calculated.
    createCharge("c", null, null),
  ]);
  assert.deepEqual(groups.map(({ price, isHome }) => [price, isHome]), [
    [0.3, true],
    [0.6, false],
  ]);
  assert.deepEqual(createAssignment(groups, [true, false]), { home: ["b", "c"], away: ["a"] });
});

test("assigned charges only change with their price", () => {
  const groups = groupByPrice([
    createCharge("new", 0.3, null),
    createCharge("a", 0.3, true),
    createCharge("b", 0.3, true),
    createCharge("exception", 0.3, false),
    createCharge("c", 0.6, false),
  ]);
  assert.deepEqual(createAssignment(groups, [true, false]), { home: ["new"], away: [] });
  assert.deepEqual(createAssignment(groups, [true, true]), { home: ["new", "c"], away: [] });
  assert.deepEqual(createAssignment(groups, [false, false]), {
    home: [],
    away: ["new", "a", "b", "exception"],
  });
});

test("the place of a new charge follows the last one at the same price", () => {
  const entries = [
    createCharge("a", 0.3, null),
    createCharge("b", 0.3, true),
    createCharge("c", 0.3, false),
    createCharge("d", null, false),
  ];
  assert.equal(guessPlace(entries, 0.3), true);
  assert.equal(guessPlace(entries, 0.5), null);
  assert.equal(guessPlace(entries, null), null);
});

/** Connection of Home Assistant that keeps its subscriptions. */
class FakeConnection extends EventTarget {
  subscriptions = [];
  failures = 0;

  async subscribeMessage(callback) {
    if (this.failures > 0) {
      this.failures -= 1;
      throw new Error("not ready");
    }
    const subscription = { callback, isActive: true };
    this.subscriptions.push(subscription);
    return async () => (subscription.isActive = false);
  }

  get active() {
    return this.subscriptions.filter(({ isActive }) => isActive);
  }
}

test("the page and the cards share one subscription", async () => {
  const connection = new FakeConnection();
  const received = { a: [], b: [] };
  const removeA = subscribeLog(connection, (data) => received.a.push(data));
  await setImmediate();
  connection.active[0].callback("first");
  const removeB = subscribeLog(connection, (data) => received.b.push(data));
  assert.deepEqual(received, { a: ["first"], b: ["first"] });
  assert.equal(connection.subscriptions.length, 1);

  // After a restart of Home Assistant the old subscription is replaced.
  connection.dispatchEvent(new Event("ready"));
  await setImmediate();
  assert.equal(connection.active.length, 1);
  connection.subscriptions[0].callback("outdated");
  connection.active[0].callback("second");
  assert.deepEqual(received.b, ["first", "second"]);

  removeA();
  removeA();
  assert.equal(connection.active.length, 1);
  removeB();
  await setImmediate();
  assert.equal(connection.active.length, 0);
  connection.dispatchEvent(new Event("ready"));
  await setImmediate();
  assert.equal(connection.subscriptions.length, 2);
});

test("a failed subscription is tried again", async (context) => {
  context.mock.timers.enable({ apis: ["setTimeout"] });
  const connection = new FakeConnection();
  connection.failures = 1;
  const remove = subscribeLog(connection, () => undefined);
  await setImmediate();
  assert.equal(connection.active.length, 0);
  context.mock.timers.tick(3000);
  await setImmediate();
  assert.equal(connection.active.length, 1);
  remove();
});

test("the card finds its vehicle and describes the last entry", () => {
  const hass = { devices: { d: { identifiers: [["other", "x"], ["refuel", "v"]] } } };
  assert.equal(findVehicleId(hass, "d"), "v");
  assert.equal(findVehicleId(hass, "deleted"), undefined);

  const locale = { language: "de", number_format: "language", date_format: "language" };
  const tools = { t: createTranslate("de"), format: new Formatter(locale, "EUR") };
  const describe = (...entries) =>
    describeLastEntry({ quantity_unit: "kWh", entries }, tools).map((text) =>
      text.replaceAll("\u00a0", " "),
    );
  const charge = { entry_type: "energy", date: "2026-05-01", quantity: 40, cost: 15.2 };
  const wash = { entry_type: "car_wash", date: "2026-05-02", cost: 12 };
  assert.deepEqual(describe(charge), ["01.05.2026", "40,00 kWh · 15,20 €"]);
  assert.deepEqual(describe(wash, charge), ["02.05.2026", "Autowäsche · 12,00 €"]);
  assert.deepEqual(describe(), ["Es gibt noch keine Einträge."]);
});

test("urgent reminders come first", () => {
  const create = (name, status, due_date, due_odometer = null) => ({
    name,
    status,
    due_date,
    due_odometer,
  });
  const sorted = sortReminders([
    create("far", "ok", null, 9000),
    create("later", "ok", "2027-01-01"),
    create("near", "ok", null, 5000),
    create("soon", "soon", "2026-06-01"),
    create("due", "due", "2026-07-01"),
  ]);
  assert.deepEqual(
    sorted.map(({ name }) => name),
    ["due", "soon", "later", "near", "far"],
  );
});

test("the plan is described in whole kilometres", () => {
  const format = new Formatter({ language: "de", number_format: "language" }, "EUR");
  const context = { t: createTranslate("de"), format };
  assert.equal(describePlan(context, 1234.4), "1.234 km über Plan");
  assert.equal(describePlan(context, -300), "300 km unter Plan");
  assert.equal(describePlan(context, -0.4), "Im Plan");
});

test("entity selectors only offer what fits", () => {
  const states = Object.fromEntries(
    ["notify.mail", "notify.phone", "sensor.level", "sensor.price"].map((id) => [
      id,
      { entity_id: id, attributes: id === "sensor.level" ? { device_class: "battery" } : {} },
    ]),
  );
  const find = (config) => findEntities(states, config).map((state) => state.entity_id);
  assert.deepEqual(
    find({ filter: [{ domain: ["notify"] }], exclude_entities: ["notify.phone"] }),
    ["notify.mail"],
  );
  assert.deepEqual(find({ filter: [{ domain: ["sensor"], device_class: ["battery"] }] }), [
    "sensor.level",
  ]);
});
