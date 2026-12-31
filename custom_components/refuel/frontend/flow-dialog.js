/**
 * Run the import and the forms for vehicles and stations of the integration in a dialog.
 *
 * The steps, their checks and their texts come from the config flow in Home
 * Assistant, so they exist only once.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

import { createField, describeError, numberInput, openDialog } from "./dialog.js";
import { h, icon } from "./dom.js";
import { parseNumber } from "./format.js";

const API = "config/config_entries";

/** Import a file. */
export function openImportDialog(context) {
  return new FlowDialog(context, {
    path: `${API}/options/flow`,
    start: { handler: context.configEntryId },
    category: "options",
    prefix: "component.refuel.options",
    title: context.t("import"),
  }).start();
}

/** Add a vehicle, or change it if an ID is given. */
export function openVehicleDialog(context, vehicleId = null) {
  return new FlowDialog(context, {
    path: `${API}/subentries/flow`,
    start: {
      handler: [context.configEntryId, "vehicle"],
      ...(vehicleId && { subentry_id: vehicleId }),
    },
    category: "config_subentries",
    prefix: "component.refuel.config_subentries.vehicle",
    title: context.t(vehicleId ? "edit_vehicle" : "add_vehicle"),
  }).start();
}

/** Add a filling station, or change it if an ID is given. */
export function openStationDialog(context, stationId = null) {
  return new FlowDialog(context, {
    path: `${API}/subentries/flow`,
    start: {
      handler: [context.configEntryId, "station"],
      ...(stationId && { subentry_id: stationId }),
    },
    category: "config_subentries",
    prefix: "component.refuel.config_subentries.station",
    title: context.t(stationId ? "edit_station" : "add_station"),
  }).start();
}

class FlowDialog {
  constructor(context, flow) {
    this.context = context;
    this.flow = flow;
    this.flowId = null;
    Object.assign(this, openDialog(context.root, flow.title, context.t));
    this.form.addEventListener("submit", (event) => {
      event.preventDefault();
      this.submit();
    });
    this.dialog.addEventListener("close", () => this.cancel());
  }

  async start() {
    const { hass } = this.context;
    await this.run(async () => {
      await hass.loadBackendTranslation(this.flow.category, "refuel");
      this.localize = await hass.loadBackendTranslation("selector", "refuel");
      return hass.callApi("POST", this.flow.path, this.flow.start);
    });
  }

  /** Forget a flow that was not finished. */
  cancel() {
    if (this.flowId) {
      this.context.hass
        .callApi("DELETE", `${this.flow.path}/${this.flowId}`)
        .catch(() => undefined);
      this.flowId = null;
    }
  }

  /** Load the next step and show it, or show what went wrong. */
  async run(load) {
    const button = this.form.querySelector("button[type=submit]");
    if (button) {
      button.disabled = true;
    }
    try {
      await this.showStep(await load());
    } catch (error) {
      this.form.querySelector(".flow-error")?.remove();
      const message = h(
        "p",
        { class: "error flow-error", role: "alert" },
        describeError(error, this.context.t),
      );
      const footer = this.form.querySelector("footer");
      if (footer) {
        footer.before(message);
        button.disabled = false;
      } else {
        this.form.replaceChildren(message);
      }
    }
  }

  configure(data) {
    return this.context.hass.callApi("POST", `${this.flow.path}/${this.flowId}`, data);
  }

  async showStep(step) {
    this.flowId = step.flow_id;
    if (!this.dialog.open) {
      // It was closed while the step was loading.
      this.cancel();
      return;
    }
    if (step.type === "menu") {
      // The page has its own button for the export.
      await this.showStep(await this.configure({ next_step_id: "import_file" }));
      return;
    }
    if (step.type === "form") {
      this.showForm(step);
      return;
    }
    // The flow has ended in Home Assistant, so there is nothing to cancel.
    this.flowId = null;
    if (step.type === "create_entry" || step.reason === "reconfigure_successful") {
      this.dialog.close();
      return;
    }
    this.form.replaceChildren(
      h("p", {}, this.localize(`${this.flow.prefix}.abort.${step.reason}`) || step.reason),
    );
  }

  showForm(step) {
    const prefix = `${this.flow.prefix}.step.${step.step_id}`;
    const placeholders = step.description_placeholders ?? {};
    const text = (key) => this.localize(`${prefix}.${key}`, placeholders);
    this.setTitle(text("title") || this.flow.title);

    this.fields = step.data_schema.map((schema) => {
      const control = this.createControl(schema);
      const field = createField(
        text(`data.${schema.name}`) || schema.name,
        control.element,
        text(`data_description.${schema.name}`),
      );
      if (control.isGroup) {
        // A label may only belong to a single input.
        const group = h("div", { class: "field", role: "group" });
        group.append(...field.element.childNodes);
        field.element = group;
      }
      const error = step.errors?.[schema.name];
      if (error) {
        field.setError(
          this.localize(`${this.flow.prefix}.error.${error}`, placeholders) || error,
        );
      }
      return { schema, control, field };
    });
    const isSubentry = this.flow.category === "config_subentries";
    // Only electric cars have a second step, but that is not known before.
    const isSubentryDone = isSubentry && step.last_step;
    const submitText = isSubentryDone ? "save" : step.step_id === "confirm" ? "done" : "next";
    this.form.replaceChildren(
      ...renderDescription(text("description")),
      ...this.fields.map(({ field }) => field.element),
      h(
        "footer",
        {},
        h("button", { type: "button", onclick: () => this.dialog.close() }, this.context.t("cancel")),
        h("button", { type: "submit", class: "primary" }, this.context.t(submitText)),
      ),
    );
    this.dialog.scrollTop = 0;
  }

  submit() {
    const { t } = this.context;
    let isValid = true;
    const inputs = this.fields.map(({ schema, control, field }) => {
      field.setError(null);
      const value = control.read();
      if (Number.isNaN(value)) {
        field.setError(t(control.errorKey ?? "invalid_number"));
        isValid = false;
      } else if (schema.required && (value === null || value === "")) {
        field.setError(t("required"));
        isValid = false;
      }
      return [schema.name, value];
    });
    if (!isValid) {
      return;
    }
    this.run(async () => {
      const data = {};
      for (const [name, value] of inputs) {
        if (value !== null && value !== "") {
          data[name] = value instanceof File ? await this.upload(value) : value;
        }
      }
      return this.configure(data);
    });
  }

  async upload(file) {
    const body = new FormData();
    body.append("file", file);
    const response = await this.context.hass.fetchWithAuth("/api/file_upload", {
      method: "POST",
      body,
    });
    if (!response.ok) {
      throw new Error(`${response.status} ${response.statusText}`);
    }
    return (await response.json()).file_id;
  }

  /** Create the input for a field, with a function that reads its value. */
  createControl(schema) {
    const { format, t } = this.context;
    const [type, config] = Object.entries(schema.selector)[0];
    const value = schema.description?.suggested_value ?? schema.default ?? null;
    if (type === "file") {
      const name = h("span", {}, t("file_choose"));
      const input = h("input", {
        type: "file",
        accept: config.accept,
        onchange: () => {
          name.textContent = input.files[0]?.name ?? t("file_choose");
        },
      });
      return {
        element: h("span", { class: "file" }, icon("file-upload-outline"), name, input),
        read: () => input.files[0] ?? null,
      };
    }
    if (type === "boolean") {
      const input = h("input", { type: "checkbox", class: "switch", checked: value });
      return { element: input, read: () => input.checked };
    }
    if (type === "date") {
      const input = h("input", { type: "date", value });
      return { element: input, read: () => input.value };
    }
    if (type === "number") {
      const input = numberInput(format.input(value));
      return {
        element: input,
        read: () => parseNumber(input.value, config.unit_of_measurement === "km"),
      };
    }
    if (type === "entity") {
      return config.multiple
        ? this.createEntityList(schema, config, value ?? [])
        : this.createEntityInput(schema.name, config, value);
    }
    if (type === "select") {
      return this.createSelect(schema, config, value);
    }
    const input = h("input", { type: "text", autocomplete: "off", value });
    return { element: input, read: () => input.value.trim() };
  }

  /** Create checkboxes for the entities that fit. */
  createEntityList(schema, config, value) {
    const { states } = this.context.hass;
    const fitting = findEntities(states, config).map((state) => state.entity_id);
    // An entity can be missing for a while, so what was saved stays in the list.
    const options = [...new Set([...fitting, ...value])].map((entityId) => ({
      value: entityId,
      label: states[entityId]?.attributes.friendly_name ?? entityId,
    }));
    return this.createSelect(schema, { options, multiple: true }, value);
  }

  /** Create an input that suggests the entities that fit. */
  createEntityInput(name, config, value) {
    const { states } = this.context.hass;
    const id = `entities-${name}`;
    const input = h("input", {
      type: "text",
      list: id,
      autocomplete: "off",
      autocapitalize: "none",
      spellcheck: "false",
      placeholder: this.context.t("entity_search"),
      value,
    });
    const options = findEntities(states, config).map((state) =>
      h("option", { value: state.entity_id }, state.attributes.friendly_name ?? state.entity_id),
    );
    return {
      element: h("span", {}, input, h("datalist", { id }, options)),
      errorKey: "invalid_entity",
      read: () => {
        const text = input.value.trim();
        // An entity can be missing for a while, so what was saved stays valid.
        return !text || states[text] || text === value ? text : NaN;
      },
    };
  }

  createSelect(schema, config, value) {
    const options = config.options.map((option) => {
      const { value: key, label } =
        typeof option === "string" ? { value: option, label: option } : option;
      const translation =
        config.translation_key &&
        this.localize(`component.refuel.selector.${config.translation_key}.options.${key}`);
      return { key, label: translation || label };
    });
    if (config.mode === "dropdown" && !config.multiple) {
      const select = h(
        "select",
        {},
        h("option", { value: "" }, this.context.t("please_choose")),
        options.map(({ key, label }) =>
          h("option", { value: key, selected: key === value }, label),
        ),
      );
      return { element: select, read: () => select.value };
    }
    const selected = new Set(config.multiple ? value : [value]);
    const inputs = options.map(({ key }) =>
      h("input", {
        type: config.multiple ? "checkbox" : "radio",
        name: schema.name,
        value: key,
        checked: selected.has(key),
      }),
    );
    const readSelected = () =>
      inputs.filter((input) => input.checked).map((input) => input.value);
    return {
      isGroup: true,
      element: h(
        "div",
        { class: "options" },
        options.length
          ? options.map(({ label }, index) => h("label", {}, inputs[index], label))
          : h("span", { class: "secondary" }, this.context.t("nothing_to_choose")),
      ),
      read: () => (config.multiple ? readSelected() : (readSelected()[0] ?? null)),
    };
  }
}

/** Return the states of the entities that an entity selector offers. */
export function findEntities(states, config) {
  const filters = [config.filter ?? []].flat();
  const excluded = config.exclude_entities ?? [];
  return Object.values(states).filter(
    ({ entity_id: entityId, attributes }) =>
      !excluded.includes(entityId) &&
      filters.some(
        ({ domain, device_class: deviceClass }) =>
          [domain].flat().includes(entityId.split(".")[0]) &&
          (!deviceClass || [deviceClass].flat().includes(attributes.device_class)),
      ),
  );
}

/** Show the paragraphs, lists and bold parts that the descriptions use. */
function renderDescription(text) {
  return (text || "")
    .split(/\n{2,}/)
    .filter(Boolean)
    .map((block) => {
      const lines = block.split("\n");
      return lines.every((line) => line.startsWith("- "))
        ? h("ul", {}, lines.map((line) => h("li", {}, renderBold(line.slice(2)))))
        : h("p", {}, renderBold(block));
    });
}

function renderBold(text) {
  return text
    .split("**")
    .map((part, index) => (index % 2 ? h("strong", {}, part) : part));
}
