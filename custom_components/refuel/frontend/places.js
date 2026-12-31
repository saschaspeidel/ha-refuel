/**
 * Charging at home compared with charging elsewhere.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

import { describeError, openDialog } from "./dialog.js";
import { h, icon } from "./dom.js";
import { renderTable } from "./table.js";

/** Return all charges of the electric cars. */
export function listCharges(vehicles) {
  return vehicles
    .filter((vehicle) => vehicle.energy_type === "electricity")
    .flatMap((vehicle) => vehicle.entries)
    .filter((entry) => entry.entry_type === "energy");
}

/** Return the sums of the charges at home, elsewhere, and of those not assigned. */
export function sumPlaces(charges) {
  const total = charges.reduce((sum, { quantity }) => sum + quantity, 0);
  return [
    ["at_home", true],
    ["elsewhere", false],
    ["not_assigned", null],
  ]
    .map(([place, isHome]) => {
      const items = charges.filter((charge) => charge.is_home === isHome);
      const quantity = items.reduce((sum, charge) => sum + charge.quantity, 0);
      const cost = items.reduce((sum, charge) => sum + charge.cost, 0);
      return {
        place,
        count: items.length,
        quantity,
        cost,
        share: total ? (quantity / total) * 100 : null,
        price: quantity ? cost / quantity : null,
      };
    })
    .filter(({ count }) => count);
}

/**
 * Return the charges by price, the most frequent price first.
 *
 * A price counts as the one at home if most of its assigned charges were there. As
 * long as nothing is assigned, the most frequent price is the best guess.
 */
export function groupByPrice(charges) {
  const groups = new Map();
  for (const charge of charges) {
    const price = getPrice(charge);
    groups.set(price, [...(groups.get(price) ?? []), charge]);
  }
  const isFirstTime = charges.every((charge) => charge.is_home === null);
  return [...groups]
    .sort(([, a], [, b]) => b.length - a.length)
    .map(([price, items], index) => {
      const homeCount = items.filter((charge) => charge.is_home === true).length;
      const awayCount = items.filter((charge) => charge.is_home === false).length;
      return {
        price,
        charges: items,
        isHome: isFirstTime ? index === 0 : homeCount > awayCount,
      };
    });
}

/**
 * Return the IDs of the charges to assign after the user has chosen the home prices.
 *
 * Charges that were assigned before only change if their price was changed. So a
 * single charge elsewhere that happened to cost the same as at home stays there.
 *
 * @param {object[]} groups The result of groupByPrice.
 * @param {boolean[]} choices For every group, if it is a price at home.
 */
export function createAssignment(groups, choices) {
  const assignment = { home: [], away: [] };
  groups.forEach((group, index) => {
    const isHome = choices[index];
    assignment[isHome ? "home" : "away"].push(
      ...group.charges
        .filter((charge) => charge.is_home === null || isHome !== group.isHome)
        .map((charge) => charge.entry_id),
    );
  });
  return assignment;
}

/** Return if the last charge at this price was at home, or null if that is unknown. */
export function guessPlace(entries, price) {
  // The entries are sorted, the latest one comes first.
  const known = entries.find(
    (entry) => entry.unit_price === price && price !== null && entry.is_home !== null,
  );
  return known?.is_home ?? null;
}

/**
 * The section with both places, or null without charges.
 *
 * @param {Function} isInPeriod Returns if a charge counts. All of them can be assigned
 *   though, so that the choice of prices does not depend on the period.
 */
export function renderPlaces(context, vehicles, isInPeriod = () => true) {
  const { t, format } = context;
  const charges = listCharges(vehicles);
  const places = sumPlaces(charges.filter(isInPeriod));
  if (!places.length) {
    return null;
  }
  const isAssigned = places.some(({ place }) => place !== "not_assigned");
  return [
    h("h2", { class: "section" }, t("home_or_elsewhere")),
    isAssigned &&
      renderTable(
        [t("place"), t("share"), t("quantity"), t("costs"), t("average_price_short")],
        places.map(({ place, share, quantity, cost, price }) => [
          t(place),
          format.unit(share, "%"),
          format.unit(quantity, "kWh"),
          format.money(cost, 0),
          format.money(price, 3),
        ]),
      ),
    !isAssigned && h("p", { class: "summary" }, t("places_unknown")),
    h(
      "div",
      { class: "actions" },
      h(
        "button",
        { type: "button", onclick: () => openPlacesDialog(context, charges) },
        icon("home-lightning-bolt"),
        t("assign_places"),
      ),
    ),
  ];
}

/** Let the user choose which prices are the ones at home. */
function openPlacesDialog(context, charges) {
  const { t, format } = context;
  const { dialog, form } = openDialog(context.root, t("assign_places"), t);
  const groups = groupByPrice(charges);
  const boxes = groups.map(({ isHome }) => h("input", { type: "checkbox", checked: isHome }));
  const message = h("p", { class: "error", role: "alert", hidden: true });
  const saveButton = h("button", { type: "submit", class: "primary" }, t("save"));
  form.append(
    h("p", {}, t("places_question")),
    h(
      "div",
      { class: "options" },
      groups.map(({ price, charges: items }, index) =>
        h(
          "label",
          {},
          boxes[index],
          h(
            "span",
            { class: "main" },
            h("span", {}, price === null ? t("no_price") : format.price(price, "kWh")),
            h(
              "small",
              {},
              items.length === 1
                ? t("charge_count_one")
                : t("charge_count", { count: format.number(items.length) }),
            ),
          ),
        ),
      ),
    ),
    h("small", {}, t("places_note")),
    message,
    h("footer", {}, saveButton),
  );
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    saveButton.disabled = true;
    message.hidden = true;
    try {
      await context.callWS({
        type: "refuel/entry/assign_place",
        ...createAssignment(
          groups,
          boxes.map((box) => box.checked),
        ),
      });
      dialog.close();
    } catch (error) {
      message.textContent = describeError(error, t);
      message.hidden = false;
      saveButton.disabled = false;
    }
  });
}

/** Return the price per kWh. Tiny differences come from rounded totals. */
function getPrice({ unit_price: unitPrice, cost, quantity }) {
  const price = unitPrice ?? (quantity ? cost / quantity : null);
  return price === null ? null : Number(price.toFixed(3));
}
