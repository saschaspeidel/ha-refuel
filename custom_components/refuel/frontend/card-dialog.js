/**
 * Open the dialog for entries outside of the page of Refuel.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

import { h } from "./dom.js";
import { openEntryDialog } from "./entry-dialog.js";
import { STYLES } from "./styles.js";

/**
 * Open the dialog for a new entry in an element of its own.
 *
 * It must not be part of the card, because dashboards replace their cards at any time.
 */
export function openEntryDialogOnBody(hass, vehicle, { t, format }) {
  // The styles are made for a whole page, but only the dialog may take up space.
  const host = h("div", {
    style: "position: fixed; min-height: 0; width: 0; height: 0;",
    dark: Boolean(hass.themes?.darkMode),
    lang: format.language,
  });
  const root = host.attachShadow({ mode: "open" });
  root.append(h("style", {}, STYLES));
  document.body.append(host);
  const dialog = openEntryDialog(
    { root, t, format, callWS: (message) => hass.callWS(message) },
    vehicle,
  );
  dialog.addEventListener("close", () => host.remove());
}
