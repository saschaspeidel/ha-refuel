/**
 * Turn the monthly sums from Home Assistant into what the charts show.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

export const PERIOD_RECENT = "recent";
export const PERIOD_ALL = "all";

const SUMS = [
  "distance",
  "quantity",
  "energy_cost",
  "distance_cost",
  "distance_quantity",
  "car_wash_cost",
  "tyre_change_cost",
];

/** Return all years with entries, latest first. */
export function listYears(vehicles) {
  const years = new Set(
    vehicles.flatMap((vehicle) => vehicle.months.map(({ month }) => month.slice(0, 4))),
  );
  return [...years].sort().reverse();
}

/** Add up the figures of several months. */
export function sumMonths(months) {
  const sum = Object.fromEntries(SUMS.map((key) => [key, 0]));
  for (const month of months) {
    for (const key of SUMS) {
      sum[key] += month[key];
    }
  }
  return { ...sum, cost_per_km: sum.distance ? sum.distance_cost / sum.distance : null };
}

/**
 * Return the bars of a period: months, or years if the period is everything.
 *
 * @param {object[]} vehicles
 * @param {string} period PERIOD_RECENT for twelve months, PERIOD_ALL or a year.
 * @param {string} currentMonth YYYY-MM
 * @returns {{key: string, isYear: boolean}[]} Bars with their sums. The key is
 *   YYYY-MM or YYYY. Months and years without entries are included.
 */
export function createBuckets(vehicles, period, currentMonth) {
  const months = vehicles.flatMap((vehicle) => vehicle.months);
  const isYear = period === PERIOD_ALL;
  return listKeys(vehicles, months, period, currentMonth).map((key) => ({
    key,
    isYear,
    ...sumMonths(months.filter(({ month }) => month.startsWith(key))),
  }));
}

/** Return if a date in the format YYYY-MM-DD belongs to one of the bars. */
export function isInBuckets(date, buckets) {
  return buckets.some(({ key }) => date.startsWith(key));
}

function listKeys(vehicles, months, period, currentMonth) {
  if (period === PERIOD_ALL) {
    const years = months.map(({ month }) => Number(month.slice(0, 4)));
    if (!years.length) {
      return [];
    }
    const first = Math.min(...years);
    return Array.from({ length: Math.max(...years) - first + 1 }, (_, index) =>
      String(first + index),
    );
  }
  if (period !== PERIOD_RECENT) {
    return Array.from({ length: 12 }, (_, index) => formatMonth(period, index));
  }
  // The log of an archived vehicle has ended, so today would show nothing.
  let end = currentMonth;
  if (months.length && vehicles.every((vehicle) => vehicle.archived)) {
    end = months.map(({ month }) => month).sort().at(-1);
  }
  const [year, month] = end.split("-").map(Number);
  return Array.from({ length: 12 }, (_, index) => formatMonth(year, month - 12 + index));
}

/** Return YYYY-MM. The index of the month starts at 0 and can be negative. */
function formatMonth(year, index) {
  const months = Number(year) * 12 + index;
  return `${Math.floor(months / 12)}-${String((months % 12) + 1).padStart(2, "0")}`;
}

/**
 * Return why an odometer reading does not fit to the other entries, or null.
 *
 * @returns {{date: string, odometer: number}|null} The entry it contradicts.
 */
export function findOdometerConflict(entries, date, odometer, entryId) {
  return (
    entries.find(
      (entry) =>
        entry.entry_id !== entryId &&
        entry.odometer !== null &&
        ((entry.date < date && entry.odometer > odometer) ||
          (entry.date > date && entry.odometer < odometer)),
    ) ?? null
  );
}

/** Return the vehicles with those of the user first, otherwise in the same order. */
export function sortOwnFirst(vehicles) {
  return vehicles.toSorted((a, b) => Number(b.is_own) - Number(a.is_own));
}

/** Return the highest odometer reading up to a date, or null. */
export function findPreviousOdometer(vehicle, date, entryId) {
  const readings = vehicle.entries
    .filter(
      (entry) =>
        entry.entry_id !== entryId && entry.odometer !== null && entry.date <= date,
    )
    .map((entry) => entry.odometer);
  return readings.length ? Math.max(...readings) : vehicle.initial_odometer;
}
