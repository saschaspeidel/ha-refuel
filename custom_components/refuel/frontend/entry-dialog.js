/**
 * Dialog that adds, changes and deletes a log entry.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

import { findOdometerConflict, findPreviousOdometer } from "./data.js";
import { createField, createSegments, describeError, numberInput, openDialog } from "./dialog.js";
import { h } from "./dom.js";
import { parseNumber, toIsoDate } from "./format.js";
import { guessPlace } from "./places.js";

const ENERGY = "energy";

/**
 * @param {object} context Common tools of the page: root, t, format, callWS.
 * @param {object} vehicle
 * @param {object|null} entry The entry to change, or null for a new one.
 * @param {object|null} suggestion The charge or fill that the new entry confirms.
 * @returns {HTMLDialogElement}
 */
export function openEntryDialog(context, vehicle, entry = null, suggestion = null) {
  const { t, format } = context;
  const isElectric = vehicle.energy_type === "electricity";
  const confirmKey = isElectric ? "confirm_charge" : "confirm_fill";
  const { dialog, form } = openDialog(
    context.root,
    `${vehicle.name}: ${t(entry ? "edit_entry" : suggestion ? confirmKey : "add_entry")}`,
    t,
  );

  // What the fields show at first.
  const initial = entry ?? (suggestion && createEntryValues(suggestion, isElectric));

  let entryType = entry?.entry_type ?? ENERGY;
  // Batteries are rarely charged completely, tanks usually are.
  let isFull = initial ? initial.is_full || initial.level_after === 100 : !isElectric;
  if (initial && initial.level_after !== null && initial.level_after < 100) {
    isFull = false;
  }

  const date = createField(
    t("date"),
    h("input", { type: "date", value: initial?.date ?? toIsoDate(new Date()) }),
  );
  const odometer = createField(
    `${t("odometer")} (km)`,
    numberInput(format.input(initial?.odometer)),
  );
  const quantity = createField(
    `${t("quantity")} (${vehicle.quantity_unit})`,
    numberInput(format.input(initial?.quantity)),
    suggestion?.is_estimated && t("quantity_estimated"),
  );
  const unitPrice = createField(
    t("unit_price", { unit: vehicle.quantity_unit }),
    numberInput(format.input(initial?.unit_price)),
  );
  const cost = createField(
    `${t("cost")} (${format.currency})`,
    numberInput(format.input(initial?.cost)),
  );
  const level = createField(
    `${t("level")} (%)`,
    numberInput(initial?.level_after === 100 ? "" : format.input(initial?.level_after)),
    t(vehicle.capacity === null ? "level_hint_capacity" : "level_hint"),
  );
  // Null as long as neither the user nor an earlier charge has told it.
  let isHome = entry?.is_home ?? null;
  let isPlaceChosen = Boolean(entry);
  const places = createSegments(
    "place",
    [
      ["home", t("at_home")],
      ["away", t("elsewhere")],
    ],
    null,
    (value) => {
      isHome = value === "home";
      isPlaceChosen = true;
    },
  );
  const place = h("fieldset", {}, h("legend", {}, t("charged_where")), places);
  const comment = createField(
    t("comment"),
    h("input", { type: "text", autocomplete: "off", value: initial?.comment ?? "" }),
  );
  const numbers = h(
    "div",
    { class: "columns" },
    quantity.element,
    unitPrice.element,
  );
  const tank = h(
    "fieldset",
    {},
    h("legend", {}, t(isElectric ? "battery_after" : "tank_after")),
    createSegments(
      "full",
      [
        ["yes", t("full")],
        ["no", t("partial")],
      ],
      isFull ? "yes" : "no",
      (value) => {
        isFull = value === "yes";
        update();
      },
    ),
    level.element,
  );
  const message = h("p", { class: "error", role: "alert", hidden: true });
  const saveButton = h("button", { type: "submit", class: "primary" }, t("save"));

  function update() {
    const isEnergy = entryType === ENERGY;
    numbers.hidden = !isEnergy;
    tank.hidden = !isEnergy;
    place.hidden = !isEnergy || !isElectric;
    level.element.hidden = isFull;
    cost.setHint(isEnergy ? t("cost_hint") : null);
    updateOdometerHint();
  }

  /** Select the place of a new charge by its price, until the user chooses one. */
  function updatePlace() {
    if (!isPlaceChosen) {
      isHome = guessPlace(vehicle.entries, parseNumber(unitPrice.input.value));
    }
    for (const input of places.querySelectorAll("input")) {
      input.checked = isHome !== null && (input.value === "home") === isHome;
    }
  }

  /** Show the previous reading, the distance, or that something does not fit. */
  function updateOdometerHint() {
    const day = date.input.value;
    const value = parseNumber(odometer.input.value, true);
    const previous = day ? findPreviousOdometer(vehicle, day, entry?.entry_id) : null;
    if (value === null || Number.isNaN(value)) {
      odometer.setHint(
        previous === null
          ? null
          : t("odometer_previous", { value: format.unit(previous, "km") }),
      );
      return;
    }
    const conflict = day
      ? findOdometerConflict(vehicle.entries, day, value, entry?.entry_id)
      : null;
    if (conflict) {
      odometer.setHint(
        t("odometer_conflict", {
          date: format.date(conflict.date),
          value: format.unit(conflict.odometer, "km"),
        }),
        true,
      );
    } else {
      odometer.setHint(
        previous === null || value < previous
          ? null
          : t("odometer_distance", { value: format.unit(value - previous, "km") }),
      );
    }
  }

  connectAmounts(quantity.input, unitPrice.input, cost.input, format, () => entryType === ENERGY);
  // After connectAmounts, because that can change the price.
  numbers.addEventListener("input", updatePlace);
  cost.input.addEventListener("input", updatePlace);
  date.input.addEventListener("input", updateOdometerHint);
  odometer.input.addEventListener("input", updateOdometerHint);

  /** Return the entry as entered, or null after marking the invalid fields. */
  function readEntry() {
    let firstInvalid = null;
    const fail = (field, key) => {
      field.setError(t(key));
      firstInvalid ??= field;
    };
    const read = (field, { isRequired = false, isWhole = false } = {}) => {
      field.setError(null);
      const value = parseNumber(field.input.value, isWhole);
      if (Number.isNaN(value)) {
        fail(field, "invalid_number");
      } else if (value === null && isRequired) {
        fail(field, "required");
      }
      return value;
    };
    const isEnergy = entryType === ENERGY;
    const values = {
      vehicle_id: vehicle.vehicle_id,
      entry_type: entryType,
      date: date.input.value,
      comment: comment.input.value.trim() || null,
    };
    date.setError(null);
    if (!values.date) {
      fail(date, "invalid_date");
    }
    values.odometer = read(odometer, { isRequired: isEnergy, isWhole: true });
    if (isEnergy) {
      values.quantity = read(quantity, { isRequired: true });
      values.unit_price = read(unitPrice);
    }
    values.cost = read(cost, { isRequired: true });
    if (isEnergy) {
      if (values.unit_price === null && values.quantity) {
        values.unit_price = round(values.cost / values.quantity, 3);
      }
      Object.assign(values, readLevel(read, fail));
      if (isElectric) {
        values.is_home = isHome;
      }
    }
    firstInvalid?.input.focus();
    return firstInvalid ? null : values;
  }

  function readLevel(read, fail) {
    if (isFull) {
      // Imported charges are marked as full without being it. Only what is entered
      // here is reliable, so it is stored as a level.
      const wasOnlyMarked = entry?.is_full && entry.level_after === null;
      return { is_full: true, level_after: isElectric && !wasOnlyMarked ? 100 : null };
    }
    const value = read(level);
    if (value > 100) {
      fail(level, "invalid_level");
    }
    return { is_full: value === 100, level_after: value };
  }

  /** Run a command and close the dialog, or show what went wrong. */
  async function run(command) {
    const buttons = [...form.querySelectorAll("button")];
    buttons.forEach((button) => (button.disabled = true));
    message.hidden = true;
    try {
      await context.callWS(command);
      dialog.close();
    } catch (error) {
      message.textContent = describeError(error, t);
      message.hidden = false;
      buttons.forEach((button) => (button.disabled = false));
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const values = readEntry();
    if (values) {
      run({
        type: "refuel/entry/save",
        ...(entry && { entry_id: entry.entry_id }),
        ...(suggestion && { suggestion_id: suggestion.suggestion_id }),
        entry: values,
      });
    }
  });

  const typeSelect = createSegments(
    "type",
    [
      [ENERGY, t(isElectric ? "charge" : "refuel")],
      ["car_wash", t("car_wash")],
      ["tyre_change", t("tyre_change")],
    ],
    entryType,
    (value) => {
      entryType = value;
      update();
    },
  );
  form.append(
    // A suggestion is always a charge or fill.
    ...(suggestion ? [] : [typeSelect]),
    h("div", { class: "columns" }, date.element, odometer.element),
    numbers,
    cost.element,
    place,
    tank,
    comment.element,
    message,
    h(
      "footer",
      {},
      entry &&
        createDeleteButton(t("delete"), t("delete_confirm"), () =>
          run({ type: "refuel/entry/delete", entry_id: entry.entry_id }),
        ),
      suggestion &&
        createDeleteButton(t("dismiss"), t("dismiss_confirm"), () =>
          run({
            type: "refuel/suggestion/dismiss",
            suggestion_id: suggestion.suggestion_id,
          }),
        ),
      saveButton,
    ),
  );
  update();
  updatePlace();
  return dialog;
}

/** Return the entry that a suggestion stands for. What is not known stays empty. */
export function createEntryValues(suggestion, isElectric) {
  const { quantity, unit_price: unitPrice } = suggestion;
  return {
    date: toIsoDate(new Date(suggestion.start)),
    odometer: suggestion.odometer,
    quantity,
    unit_price: unitPrice,
    cost: quantity === null || unitPrice === null ? null : round(quantity * unitPrice, 2),
    // Batteries are rarely charged completely, tanks usually are.
    is_full: suggestion.level_after === 100 || (!isElectric && suggestion.level_after === null),
    level_after: suggestion.level_after,
    comment: suggestion.comment,
  };
}

/** Create a button that has to be pressed twice. */
function createDeleteButton(label, question, onconfirm) {
  let isArmed = false;
  const button = h(
    "button",
    {
      type: "button",
      class: "danger",
      onclick: () => {
        if (isArmed) {
          onconfirm();
          return;
        }
        isArmed = true;
        button.textContent = question;
      },
      onblur: () => {
        isArmed = false;
        button.textContent = label;
      },
    },
    label,
  );
  return button;
}

/**
 * Calculate one amount from the other two.
 *
 * This is the one that was not entered. If all were entered, a new total changes the
 * price and anything else changes the total, because the quantity was measured.
 */
function connectAmounts(quantity, unitPrice, cost, format, isActive) {
  const read = (input) => parseNumber(input.value);
  const calculate = new Map([
    [cost, () => round(read(quantity) * read(unitPrice), 2)],
    [unitPrice, () => round(read(cost) / read(quantity), 3)],
    [quantity, () => round(read(cost) / read(unitPrice), 2)],
  ]);
  const inputs = [...calculate.keys()];
  const entered = new Set(inputs.filter((input) => input.value));
  for (const input of inputs) {
    input.addEventListener("input", () => {
      if (!input.value) {
        entered.delete(input);
        return;
      }
      entered.add(input);
      if (!isActive() || entered.size < 2) {
        return;
      }
      const target =
        inputs.find((other) => !entered.has(other)) ?? (input === cost ? unitPrice : cost);
      const value = calculate.get(target)();
      if (Number.isFinite(value)) {
        target.value = format.input(value);
        entered.delete(target);
      }
    });
  }
}

function round(value, digits) {
  return Number(value.toFixed(digits));
}
