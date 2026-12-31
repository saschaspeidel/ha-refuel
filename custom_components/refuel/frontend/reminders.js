/**
 * Reminders of a vehicle: the list and the dialog that changes them.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

import {
  createConfirmButton,
  createField,
  describeError,
  numberInput,
  openDialog,
} from "./dialog.js";
import { h, icon } from "./dom.js";
import { parseNumber } from "./format.js";

const STATUS_ORDER = ["due", "soon", "ok"];
// Names to choose from, any other is possible as well.
const EXAMPLES = ["tyre_change", "inspection", "service"];
const DEFAULTS = {
  name: "",
  due_date: null,
  due_odometer: null,
  interval_months: null,
  interval_distance: null,
  notice_days: 14,
  notice_distance: 500,
};

/** Return the reminders with the most urgent ones first. */
export function sortReminders(reminders) {
  return reminders.toSorted(
    (a, b) =>
      STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status) ||
      (a.due_date ?? "9999").localeCompare(b.due_date ?? "9999") ||
      (a.due_odometer ?? Infinity) - (b.due_odometer ?? Infinity) ||
      a.name.localeCompare(b.name),
  );
}

/** The reminders of a vehicle. */
export function renderReminders(context, vehicle) {
  const { t } = context;
  if (!vehicle.reminders.length) {
    return [h("p", { class: "empty" }, t("no_reminders"))];
  }
  return [
    h(
      "div",
      { class: "card list" },
      sortReminders(vehicle.reminders).map((reminder) =>
        renderReminder(context, vehicle, reminder),
      ),
    ),
  ];
}

/** The reminders of all vehicles that need attention, or false. */
export function renderDueReminders(context, vehicles, isNameShown = false) {
  const rows = vehicles.flatMap((vehicle) =>
    sortReminders(vehicle.reminders)
      .filter(({ status }) => status !== "ok")
      .map((reminder) => renderReminder(context, vehicle, reminder, isNameShown)),
  );
  return (
    rows.length > 0 && [
      h("h2", { class: "section" }, context.t("reminders")),
      h("div", { class: "card list" }, rows),
    ]
  );
}

function renderReminder(context, vehicle, reminder, isNameShown = false) {
  const { t, format } = context;
  const due = [
    reminder.due_date && format.date(reminder.due_date),
    reminder.due_odometer !== null && format.unit(reminder.due_odometer, "km"),
  ].filter(Boolean);
  return h(
    "button",
    {
      type: "button",
      class: "entry",
      onclick: () => context.editReminder(vehicle, reminder),
    },
    icon("bell-outline"),
    h(
      "span",
      { class: "main" },
      h("span", {}, [isNameShown && vehicle.name, reminder.name].filter(Boolean).join(" · ")),
      h("small", {}, due.join(" · ")),
    ),
    reminder.status !== "ok" &&
      h("span", { class: "side" }, h("span", { class: reminder.status }, t(reminder.status))),
  );
}

/**
 * @param {object} context Common tools of the page: root, t, format, callWS.
 * @param {object} vehicle
 * @param {object|null} reminder The reminder to change, or null for a new one.
 */
export async function openReminderDialog(context, vehicle, reminder = null) {
  const { t, format } = context;
  const users = await context.callWS({ type: "refuel/reminder/recipients" });
  const { dialog, form } = openDialog(
    context.root,
    `${vehicle.name}: ${t(reminder ? "edit_reminder" : "add_reminder")}`,
    t,
  );
  const initial = reminder ?? { ...DEFAULTS, recipients: vehicle.users };
  const createNumber = (label, key, hint) =>
    createField(t(label), numberInput(format.input(initial[key])), hint);

  const name = createField(
    t("name"),
    h("input", { type: "text", list: "reminder-names", autocomplete: "off", value: initial.name }),
  );
  const dueDate = createField(
    t("due_date"),
    h("input", { type: "date", value: initial.due_date ?? "" }),
  );
  const dueOdometer = createNumber(
    "due_odometer",
    "due_odometer",
    vehicle.current_odometer !== null &&
      t("odometer_current", { value: format.unit(vehicle.current_odometer, "km") }),
  );
  const months = createNumber("months", "interval_months");
  const distance = createNumber("kilometres", "interval_distance");
  const noticeDays = createNumber("days", "notice_days");
  const noticeDistance = createNumber("kilometres", "notice_distance");
  const recipients = users.map((user) => ({
    user,
    input: h("input", {
      type: "checkbox",
      checked: initial.recipients.includes(user.user_id),
    }),
  }));
  const message = h("p", { class: "error", role: "alert", hidden: true });

  const createGroup = (label, hint, ...fields) =>
    h(
      "fieldset",
      {},
      h("legend", {}, t(label)),
      h("div", { class: "columns" }, fields.map(({ element }) => element)),
      h("small", {}, t(hint)),
    );

  function showMessage(text) {
    message.textContent = text ?? "";
    message.hidden = !text;
  }

  /** Return the reminder as entered, or null after showing what is wrong. */
  function readReminder() {
    let firstInvalid = null;
    const fail = (field, key) => {
      field.setError(t(key));
      firstInvalid ??= field;
    };
    const read = (field, { isInteger = false, min = 0 } = {}) => {
      field.setError(null);
      const value = parseNumber(field.input.value, true);
      if (Number.isNaN(value)) {
        fail(field, "invalid_number");
      } else if (value !== null && (value < min || (isInteger && !Number.isInteger(value)))) {
        fail(field, "invalid_whole");
      }
      return value;
    };
    name.setError(null);
    const values = {
      vehicle_id: vehicle.vehicle_id,
      name: name.input.value.trim(),
      due_date: dueDate.input.value || null,
      due_odometer: read(dueOdometer),
      interval_months: read(months, { isInteger: true, min: 1 }),
      interval_distance: read(distance, { min: 1 }),
      notice_days: read(noticeDays, { isInteger: true }) ?? 0,
      notice_distance: read(noticeDistance) ?? 0,
      recipients: recipients
        .filter(({ input }) => input.checked)
        .map(({ user }) => user.user_id),
    };
    if (!values.name) {
      fail(name, "required");
    }
    const isDueMissing = values.due_date === null && values.due_odometer === null;
    showMessage(isDueMissing && t("due_required"));
    firstInvalid?.input.focus();
    return firstInvalid || isDueMissing ? null : values;
  }

  /** Run a command and close the dialog, or show what went wrong. */
  async function run(command) {
    const buttons = [...form.querySelectorAll("button")];
    buttons.forEach((button) => (button.disabled = true));
    showMessage(null);
    try {
      await context.callWS(command);
      dialog.close();
    } catch (error) {
      showMessage(describeError(error, t));
      buttons.forEach((button) => (button.disabled = false));
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const values = readReminder();
    if (values) {
      run({
        type: "refuel/reminder/save",
        ...(reminder && { reminder_id: reminder.reminder_id }),
        reminder: values,
      });
    }
  });

  form.append(
    name.element,
    h("datalist", { id: "reminder-names" }, EXAMPLES.map((key) => h("option", { value: t(key) }))),
    h("div", { class: "columns" }, dueDate.element, dueOdometer.element),
    createGroup("repeat", "repeat_hint", months, distance),
    createGroup("notice", "notice_hint", noticeDays, noticeDistance),
    h(
      "fieldset",
      {},
      h("legend", {}, t("recipients")),
      h(
        "div",
        { class: "options" },
        recipients.map(({ user, input }) =>
          h(
            "label",
            {},
            input,
            h(
              "span",
              { class: "main" },
              h("span", {}, user.name),
              !user.has_phone && h("small", {}, t("no_phone")),
            ),
          ),
        ),
      ),
      h("small", {}, t("recipients_hint")),
    ),
    message,
    h(
      "footer",
      {},
      reminder &&
        createConfirmButton(t("delete"), t("delete_confirm"), () =>
          run({ type: "refuel/reminder/delete", reminder_id: reminder.reminder_id }),
        ),
      reminder &&
        createConfirmButton(
          t("completed"),
          t("completed_confirm"),
          () => run({ type: "refuel/reminder/complete", reminder_id: reminder.reminder_id }),
          "",
        ),
      h("button", { type: "submit", class: "primary" }, t("save")),
    ),
  );
}
