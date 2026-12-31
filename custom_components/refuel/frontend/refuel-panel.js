/**
 * The page of Refuel in the sidebar of Home Assistant.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

import { renderComparison } from "./comparison.js";
import { PERIOD_RECENT } from "./data.js";
import { describeError } from "./dialog.js";
import { h, iconButton } from "./dom.js";
import { openEntryDialog } from "./entry-dialog.js";
import { openImportDialog, openStationDialog, openVehicleDialog } from "./flow-dialog.js";
import { openPictureDialog } from "./picture-dialog.js";
import { Formatter } from "./format.js";
import { chooseFuel, loadHistory, renderPrices } from "./prices.js";
import { createTranslate } from "./strings.js";
import { STYLES } from "./styles.js";
import {
  renderEntries,
  renderEvaluation,
  renderOverview,
  renderVehicles,
} from "./views.js";

const RETRY_DELAY = 3000;
const HISTORY_MAX_AGE = 600_000;

/**
 * Home Assistant sets the properties hass, narrow and route. It sets hass again
 * after every change of any state, so only relevant changes render the page.
 */
class RefuelPanel extends HTMLElement {
  #hass;
  #narrow = false;
  #route = { prefix: "/refuel", path: "" };
  #data = null;
  // Pictures as data URL by their hash.
  #pictures = new Map();
  // Prices of the last days, with the sensors and the time they were loaded for.
  #history = { key: "", loaded: 0, points: null };
  #unsubscribe = null;
  #retryTimer = null;
  // Increases with every new subscription, so that outdated ones can be noticed.
  #subscriptionId = 0;
  #scrollPositions = new Map();
  #onReady = () => this.#subscribe();
  #content = h("div", { class: "page" });
  // What the user has chosen on the page, kept while the views change.
  #view = { period: PERIOD_RECENT, isArchiveOpen: false, fuel: null };

  constructor() {
    super();
    const root = this.attachShadow({ mode: "open" });
    root.append(h("style", {}, STYLES), this.#content);
  }

  set hass(hass) {
    const previous = this.#hass;
    this.#hass = hass;
    this.toggleAttribute("dark", Boolean(hass.themes?.darkMode));
    if (!previous && this.isConnected) {
      this.#connect();
    }
    if (
      previous?.locale !== hass.locale ||
      previous?.config.currency !== hass.config.currency ||
      previous?.user !== hass.user ||
      this.#havePricesChanged(previous, hass)
    ) {
      this.#render();
    }
  }

  get hass() {
    return this.#hass;
  }

  set narrow(narrow) {
    if (narrow !== this.#narrow) {
      this.#narrow = narrow;
      this.#render();
    }
  }

  set route(route) {
    if (route.path === this.#route.path) {
      return;
    }
    this.#scrollPositions.set(this.#route.path, window.scrollY);
    this.#route = route;
    this.#render();
    window.scrollTo(0, this.#scrollPositions.get(route.path) ?? 0);
  }

  connectedCallback() {
    if (this.#hass) {
      this.#connect();
    }
  }

  disconnectedCallback() {
    this.#hass?.connection.removeEventListener("ready", this.#onReady);
    this.#cancelSubscription();
  }

  #connect() {
    // The library would subscribe again itself, but gives up if Refuel is not
    // ready yet after a restart of Home Assistant.
    this.#hass.connection.addEventListener("ready", this.#onReady);
    this.#subscribe();
  }

  #cancelSubscription() {
    this.#subscriptionId += 1;
    clearTimeout(this.#retryTimer);
    this.#unsubscribe?.().catch(() => undefined);
    this.#unsubscribe = null;
  }

  /** Receive the log now and after every change. */
  async #subscribe() {
    this.#cancelSubscription();
    const id = this.#subscriptionId;
    try {
      const unsubscribe = await this.#hass.connection.subscribeMessage(
        (data) => {
          if (id === this.#subscriptionId) {
            this.#data = data;
            this.#render();
            this.#loadPictures();
          }
        },
        { type: "refuel/subscribe" },
        { resubscribe: false },
      );
      if (id === this.#subscriptionId) {
        this.#unsubscribe = unsubscribe;
      } else {
        await unsubscribe();
      }
    } catch {
      if (id === this.#subscriptionId) {
        this.#retryTimer = setTimeout(() => this.#subscribe(), RETRY_DELAY);
      }
    }
  }

  /** Load the pictures that are new or have changed, and forget the others. */
  async #loadPictures() {
    const vehicles = this.#data.vehicles.filter((vehicle) => vehicle.picture_hash);
    const hashes = new Set(vehicles.map((vehicle) => vehicle.picture_hash));
    for (const hash of this.#pictures.keys()) {
      if (!hashes.has(hash)) {
        this.#pictures.delete(hash);
      }
    }
    const missing = vehicles.filter((vehicle) => !this.#pictures.has(vehicle.picture_hash));
    // A picture that cannot be loaded is left out and tried again with the next change.
    await Promise.allSettled(
      missing.map(async ({ vehicle_id, picture_hash }) => {
        const { picture } = await this.#hass.callWS({
          type: "refuel/picture/get",
          vehicle_id,
        });
        if (picture) {
          this.#pictures.set(picture_hash, `data:image/jpeg;base64,${picture}`);
        }
      }),
    );
    if (missing.length) {
      this.#render();
    }
  }

  /** Return if the page shows prices and one of them is new. */
  #havePricesChanged(previous, hass) {
    return (
      this.#route.path === "/prices" &&
      (this.#data?.stations ?? [])
        .flatMap((station) => Object.values(station.price_entities))
        .some((entityId) => previous?.states[entityId] !== hass.states[entityId])
    );
  }

  /** Return the prices of the last days. Those not loaded yet appear later. */
  #getHistory(fuel) {
    const entityIds = this.#data.stations
      .map((station) => station.price_entities[fuel])
      .filter(Boolean);
    const key = entityIds.join();
    const isOther = key !== this.#history.key;
    if (key && (isOther || Date.now() - this.#history.loaded > HISTORY_MAX_AGE)) {
      const points = isOther ? null : this.#history.points;
      const history = { key, loaded: Date.now(), points };
      this.#history = history;
      loadHistory((message) => this.#hass.callWS(message), entityIds).then(
        (loaded) => {
          history.points = loaded;
          if (history === this.#history && this.#route.path === "/prices") {
            this.#render();
          }
        },
        // Without the recorder there are only the current prices.
        () => undefined,
      );
    }
    return this.#history.points;
  }

  /** Return the tools that the views and dialogs share. */
  #createContext() {
    const hass = this.#hass;
    const t = createTranslate(hass.locale.language);
    const context = {
      t,
      format: new Formatter(hass.locale, hass.config.currency),
      hass,
      root: this.shadowRoot,
      view: this.#view,
      pictures: this.#pictures,
      isAdmin: hass.user.is_admin,
      configEntryId: this.#data?.config_entry_id,
      callWS: (message) => this.#hass.callWS(message),
      render: () => this.#render(),
      link: (path, attributes, ...children) => this.#createLink(path, attributes, ...children),
      editEntry: (vehicle, entry) => openEntryDialog(context, vehicle, entry),
      confirmSuggestion: (vehicle, suggestion) =>
        openEntryDialog(context, vehicle, null, suggestion),
      editVehicle: (vehicleId) => openVehicleDialog(context, vehicleId),
      editStation: (stationId) => openStationDialog(context, stationId),
      editPicture: (vehicle) => openPictureDialog(context, vehicle),
      importFile: () => openImportDialog(context),
      exportLog: (vehicleId) => this.#export(t, vehicleId),
    };
    return context;
  }

  #createLink(path, attributes, ...children) {
    const { replace = false, ...rest } = attributes;
    return h(
      "a",
      {
        href: `${this.#route.prefix}${path}`,
        ...rest,
        onclick: (event) => {
          if (event.ctrlKey || event.metaKey || event.shiftKey) {
            return;
          }
          event.preventDefault();
          this.#navigate(path, replace);
        },
      },
      children,
    );
  }

  /** Change the address, Home Assistant then sets the new route. */
  #navigate(path, replace = false) {
    const url = `${this.#route.prefix}${path}`;
    if (replace) {
      history.replaceState(history.state, "", url);
    } else {
      history.pushState(null, "", url);
    }
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace } }));
  }

  /** Download the log of one vehicle or of all. */
  async #export(t, vehicleId) {
    const query = vehicleId ? `?vehicle=${encodeURIComponent(vehicleId)}` : "";
    try {
      const { path } = await this.#hass.callWS({
        type: "auth/sign_path",
        path: `/api/refuel/export${query}`,
      });
      // The apps only download links that open in a new window.
      const link = h("a", { href: path, target: "_blank", download: "" });
      this.shadowRoot.append(link);
      link.click();
      link.remove();
    } catch (error) {
      this.dispatchEvent(
        new CustomEvent("hass-notification", {
          detail: { message: describeError(error, t) },
          bubbles: true,
          composed: true,
        }),
      );
    }
  }

  #render() {
    if (!this.#hass) {
      return;
    }
    const context = this.#createContext();
    const { t } = context;
    this.lang = context.format.language;
    const [section, vehicleId, tab] = this.#route.path.split("/").filter(Boolean);

    let title = "Refuel";
    let tabs = [
      ["", t("vehicles"), !["overview", "comparison", "prices"].includes(section)],
      ["/overview", t("overview"), section === "overview"],
      ["/comparison", t("comparison"), section === "comparison"],
      ["/prices", t("prices"), section === "prices"],
    ];
    let actions = null;
    let button = null;
    let content;
    if (section === "vehicle") {
      const vehicle = this.#data?.vehicles.find((item) => item.vehicle_id === vehicleId);
      const base = `/vehicle/${vehicleId}`;
      title = vehicle?.name ?? "Refuel";
      const isEvaluation = tab === "evaluation";
      tabs = vehicle && [
        [base, t("entries"), !isEvaluation],
        [`${base}/evaluation`, t("evaluation"), isEvaluation],
      ];
      if (vehicle) {
        actions = [
          iconButton("export", t("export"), () => context.exportLog(vehicleId)),
          context.isAdmin &&
            iconButton("camera", t("picture"), () => context.editPicture(vehicle)),
          context.isAdmin &&
            iconButton("pencil", t("edit_vehicle"), () => context.editVehicle(vehicleId)),
        ];
        if (isEvaluation) {
          content = renderEvaluation(context, vehicle);
        } else {
          content = renderEntries(context, vehicle);
          button = iconButton("plus", t("add_entry"), () => context.editEntry(vehicle), {
            class: "icon-button filled floating",
          });
        }
      } else {
        content = h("p", { class: "empty" }, t("vehicle_unknown"));
      }
    } else if (this.#data) {
      const { stations, vehicles } = this.#data;
      if (section === "prices") {
        const fuel = chooseFuel(this.#view.fuel, stations, vehicles);
        content = renderPrices(context, stations, fuel, fuel && this.#getHistory(fuel));
      } else if (section === "overview") {
        content = renderOverview(context, vehicles);
      } else if (section === "comparison") {
        content = renderComparison(context, vehicles);
      } else {
        content = renderVehicles(context, vehicles);
      }
    }
    if (!this.#data) {
      content = h("p", { class: "empty" }, t("loading"));
    }

    this.#content.replaceChildren(
      h(
        "header",
        { class: "toolbar" },
        h("div", { class: "bar" }, this.#createNavigation(section, t), h("h1", {}, title), actions?.filter(Boolean)),
        tabs &&
          h(
            "nav",
            {},
            tabs.map(([path, label, isActive]) =>
              this.#createLink(
                path,
                { replace: true, "aria-current": isActive && "page" },
                label,
              ),
            ),
          ),
      ),
      h("main", {}, [content].flat(Infinity).filter(Boolean)),
      ...(button ? [button] : []),
    );
  }

  /** Create the button at the top left: back, or the menu if it is hidden. */
  #createNavigation(section, t) {
    if (section === "vehicle") {
      return iconButton("arrow-left", t("back"), () => this.#navigate(""));
    }
    if (!this.#narrow && this.#hass.dockedSidebar !== "always_hidden") {
      return null;
    }
    return iconButton("menu", t("menu"), () =>
      this.dispatchEvent(
        new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true }),
      ),
    );
  }
}

// The element can exist already if Refuel was updated while the page was open.
if (!customElements.get("refuel-panel")) {
  customElements.define("refuel-panel", RefuelPanel);
}
