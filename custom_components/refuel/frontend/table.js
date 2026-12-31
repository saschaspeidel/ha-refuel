/**
 * Table with several columns of figures.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

import { h } from "./dom.js";

/** Create a card with a table. The first column names the rows. */
export function renderTable(headings, rows) {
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
