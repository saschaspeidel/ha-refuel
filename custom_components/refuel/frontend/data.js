/**
 * Turn the monthly sums from Home Assistant into what the charts show.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

export const PERIOD_THIS_MONTH = "this_month";
export const PERIOD_MONTH = "month";
export const PERIOD_QUARTER = "quarter";
/** Periods of a few months, from the current calendar month backwards. */
export const SHORT_PERIODS = [PERIOD_THIS_MONTH, PERIOD_MONTH, PERIOD_QUARTER];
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

/**
 * Return the periods to choose from, without the single years.
 *
 * The log of an archived vehicle has ended, so these months would show nothing.
 */
export function listPeriods(vehicles) {
  const isInUse = vehicles.some((vehicle) => !vehicle.archived);
  return [...(isInUse ? SHORT_PERIODS : []), PERIOD_RECENT, PERIOD_ALL];
}

/** Return the chosen period, or the last twelve months if the vehicles do not have it. */
export function choosePeriod(chosen, vehicles) {
  return [...listPeriods(vehicles), ...listYears(vehicles)].includes(chosen)
    ? chosen
    : PERIOD_RECENT;
}

/** Return the months of a short period: this one, the previous one or quarter. */
export function listShortPeriod(period, currentMonth) {
  const [year, month] = currentMonth.split("-").map(Number);
  if (period === PERIOD_THIS_MONTH) {
    return [currentMonth];
  }
  if (period === PERIOD_MONTH) {
    return [formatMonth(year, month - 2)];
  }
  const start = Math.floor((month - 1) / 3) * 3 - 3;
  return [start, start + 1, start + 2].map((index) => formatMonth(year, index));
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
 * @param {string} period One of the constants above or a year. Last month and last
 *   quarter are the ones of the calendar that have ended.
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
  if (SHORT_PERIODS.includes(period)) {
    return listShortPeriod(period, currentMonth);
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
