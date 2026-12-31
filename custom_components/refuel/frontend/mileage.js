/**
 * The mileage limit of a leased car: is it on plan, and where will it end?
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

import { h } from "./dom.js";
import { renderTiles } from "./views.js";

/** Describe a difference in whole kilometres, for example "300 km over plan". */
export function describePlan({ t, format }, difference) {
  const rounded = Math.round(difference);
  if (rounded === 0) {
    return t("mileage_on_plan");
  }
  return t(rounded > 0 ? "mileage_over" : "mileage_under", {
    value: format.unit(Math.abs(rounded), "km"),
  });
}

/** The section of the evaluation, or false if the vehicle has no limit. */
export function renderMileage(context, vehicle) {
  const { t, format } = context;
  const { mileage_limit: limit, mileage } = vehicle;
  if (!limit) {
    return false;
  }
  const heading = h("h2", { class: "section" }, t("mileage_limit"));
  if (!mileage) {
    return [heading, h("p", { class: "summary" }, t("mileage_unknown"))];
  }
  const km = (value) => format.unit(value, "km");
  const excess = mileage.forecast === null ? null : mileage.forecast - limit.distance;
  return [
    heading,
    h(
      "p",
      {},
      h("strong", {}, describePlan(context, mileage.driven - mileage.planned)),
      ` · ${t("mileage_state", { date: format.date(mileage.date) })}`,
    ),
    renderTiles([
      [t("mileage_driven"), km(mileage.driven)],
      [t("mileage_planned"), km(mileage.planned)],
      [t("mileage_allowed"), km(limit.distance)],
      [t("mileage_forecast", { date: format.date(limit.end) }), km(mileage.forecast)],
      [t("mileage_monthly"), km(mileage.monthly_left)],
    ]),
    // After the end there is nothing left to change.
    excess !== null &&
      mileage.monthly_left !== null &&
      h(
        "p",
        { class: "summary" },
        t(excess > 0 ? "mileage_forecast_over" : "mileage_forecast_under", {
          value: km(Math.abs(excess)),
        }),
      ),
  ];
}
