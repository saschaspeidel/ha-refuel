/**
 * Dashboard card of a vehicle: last entry, consumption and a button to add an entry.
 *
 * Home Assistant loads this file with every page, so it only imports what the card
 * always needs. The dialog follows when it is opened.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

import { describeError } from "./dialog.js";
import { h, iconButton, navigate } from "./dom.js";
import { Formatter } from "./format.js";
import { subscribeLog } from "./log-subscription.js";
import { createTranslate } from "./strings.js";

const CARD_TYPE = "refuel-card";

const CARD_STYLES = `
ha-card { display: grid; line-height: 1.4; gap: 12px; height: 100%; padding: 16px; align-content: start; }
header { display: flex; align-items: center; gap: 12px; }
a { flex: 1; min-width: 0; color: inherit; text-decoration: none; }
h2 { margin: 0; font-size: 16px; font-weight: 500; overflow-wrap: anywhere; }
dl { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 12px 16px; margin: 0; }
dt, small, p { color: var(--secondary-text-color); font-size: 14px; }
dd { display: grid; margin: 0; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
p { margin: 0; }
button {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  padding: 0;
  color: var(--text-primary-color, #fff);
  background: var(--primary-color);
  border: 0;
  border-radius: 50%;
  cursor: pointer;
}
button:disabled { opacity: 0.5; }
:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
`;

/** Translate where Home Assistant does not provide the hass object. */
function translate(key) {
  return createTranslate(document.documentElement.lang || "en")(key);
}

/** Return the ID that Refuel uses for the vehicle of a device, or undefined. */
export function findVehicleId(hass, deviceId) {
  return hass.devices[deviceId]?.identifiers?.find(([domain]) => domain === "refuel")?.[1];
}

/** Return the texts of the last entry, first what it is and then the details. */
export function describeLastEntry(vehicle, { t, format }) {
  const [entry] = vehicle.entries;
  if (!entry) {
    return [t("no_entries")];
  }
  const what =
    entry.entry_type === "energy"
      ? format.unit(entry.quantity, vehicle.quantity_unit, 2)
      : t(entry.entry_type);
  return [format.date(entry.date), `${what} · ${format.money(entry.cost)}`];
}

/** Outside of a browser, in the tests, there are no elements. */
class RefuelCard extends (globalThis.HTMLElement ?? Object) {
  #hass;
  #config = {};
  #data = null;
  #unsubscribe = null;
  #card = h("ha-card");

  static getConfigForm() {
    return {
      schema: [
        {
          name: "device_id",
          required: true,
          selector: { device: { filter: { integration: "refuel" } } },
        },
      ],
      computeLabel: () => translate("vehicle"),
    };
  }

  static getStubConfig(hass) {
    // Archived vehicles have no entities, so this finds one that is in use.
    const entity = Object.values(hass.entities).find(({ platform }) => platform === "refuel");
    return entity ? { device_id: entity.device_id } : {};
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" }).append(h("style", {}, CARD_STYLES), this.#card);
  }

  setConfig(config) {
    if (config.device_id !== undefined && typeof config.device_id !== "string") {
      throw new Error("device_id must be the ID of a device");
    }
    this.#config = config;
    this.#render();
  }

  /** Set after every change of any state, so only relevant changes render the card. */
  set hass(hass) {
    const previous = this.#hass;
    this.#hass = hass;
    if (this.isConnected) {
      this.#subscribe();
    }
    if (
      previous?.locale !== hass.locale ||
      previous?.config.currency !== hass.config.currency ||
      previous?.devices !== hass.devices
    ) {
      this.#render();
    }
  }

  getCardSize() {
    return 3;
  }

  /** Without rows the card is as high as its content. */
  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  connectedCallback() {
    if (this.#hass) {
      this.#subscribe();
    }
  }

  disconnectedCallback() {
    this.#unsubscribe?.();
    this.#unsubscribe = null;
  }

  #subscribe() {
    this.#unsubscribe ??= subscribeLog(this.#hass.connection, (data) => {
      this.#data = data;
      this.#render();
    });
  }

  #render() {
    if (!this.#hass) {
      return;
    }
    const hass = this.#hass;
    const t = createTranslate(hass.locale.language);
    const showMessage = (key) => this.#card.replaceChildren(h("p", {}, t(key)));
    if (!this.#config.device_id) {
      showMessage("card_choose_vehicle");
      return;
    }
    if (!this.#data) {
      showMessage("loading");
      return;
    }
    const vehicleId = findVehicleId(hass, this.#config.device_id);
    const vehicle = this.#data.vehicles.find((item) => item.vehicle_id === vehicleId);
    if (!vehicle) {
      showMessage("vehicle_unknown");
      return;
    }
    const format = new Formatter(hass.locale, hass.config.currency);
    const { average_consumption: average, recent_consumption: recent } = vehicle.statistics;
    const formatConsumption = (value) => format.unit(value, vehicle.consumption_unit, 1);
    const url = `/refuel/vehicle/${vehicle.vehicle_id}`;
    this.#card.replaceChildren(
      h(
        "header",
        {},
        h(
          "a",
          {
            href: url,
            onclick: (event) => {
              if (!event.ctrlKey && !event.metaKey && !event.shiftKey) {
                event.preventDefault();
                navigate(url);
              }
            },
          },
          h("h2", {}, vehicle.name),
        ),
        iconButton(
          "plus",
          `${vehicle.name}: ${t("add_entry")}`,
          (event) => this.#addEntry(event.currentTarget, vehicle, { t, format }),
          { class: null },
        ),
      ),
      h(
        "dl",
        {},
        renderFigure(t("last_entry"), describeLastEntry(vehicle, { t, format })),
        renderFigure(t("consumption_average"), [
          formatConsumption(average),
          recent !== null && `${t("consumption_recent")}: ${format.number(recent, 1)}`,
        ]),
      ),
    );
  }

  /** Open the dialog of the page. */
  async #addEntry(button, vehicle, { t, format }) {
    button.disabled = true;
    try {
      const { openEntryDialogOnBody } = await import("./card-dialog.js");
      openEntryDialogOnBody(this.#hass, vehicle, { t, format });
    } catch (error) {
      this.dispatchEvent(
        new CustomEvent("hass-notification", {
          detail: { message: describeError(error, t) },
          bubbles: true,
          composed: true,
        }),
      );
    } finally {
      button.disabled = false;
    }
  }
}

function renderFigure(label, [value, ...details]) {
  return h(
    "div",
    {},
    h("dt", {}, label),
    h("dd", {}, h("span", {}, value), details.filter(Boolean).map((text) => h("small", {}, text))),
  );
}

// The element can exist already if Refuel was updated while the dashboard was open.
if (globalThis.customElements && !customElements.get(CARD_TYPE)) {
  customElements.define(CARD_TYPE, RefuelCard);
  window.customCards ??= [];
  window.customCards.push({
    type: CARD_TYPE,
    name: "Refuel",
    // Read when the card picker opens. The language is not known before.
    get description() {
      return translate("card_description");
    },
    preview: true,
    documentationURL: "https://github.com/saschaspeidel/ha-refuel#dashboard-card",
    getEntitySuggestion: (hass, entityId) => {
      const entity = hass.entities[entityId];
      return entity?.platform === "refuel" && entity.device_id
        ? { config: { type: `custom:${CARD_TYPE}`, device_id: entity.device_id } }
        : null;
    },
  });
}
