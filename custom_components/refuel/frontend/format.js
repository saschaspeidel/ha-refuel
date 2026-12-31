/**
 * Read and write numbers and dates the way the user has set in Home Assistant.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

/** Locale that writes numbers in the format chosen in the user profile. */
const NUMBER_LOCALES = {
  comma_decimal: ["en-US", "en"],
  decimal_comma: ["de", "es", "it"],
  space_comma: ["fr", "sv", "cs"],
  quote_decimal: ["de-CH"],
};
/** Order of the date parts by the format chosen in the user profile. */
const DATE_ORDERS = {
  DMY: ["day", "month", "year"],
  MDY: ["month", "day", "year"],
  YMD: ["year", "month", "day"],
};
const MISSING = "–";

/**
 * Parse a number that a person has typed.
 *
 * Both comma and point are accepted as decimal separator, because phones offer the
 * one of the system and not the one of the browser language.
 *
 * @param {string} text
 * @param {boolean} [isWhole] True if three digits after a single separator are
 *   thousands and no decimals, as in an odometer reading.
 * @returns {number|null} null if the field is empty, NaN if it is not a number.
 */
export function parseNumber(text, isWhole = false) {
  let value = text.replace(/[\s'’]/g, "");
  if (!value) {
    return null;
  }
  const separators = value.match(/[.,]/g) ?? [];
  const last = separators.at(-1);
  if (separators.length) {
    const position = value.lastIndexOf(last);
    const before = value.slice(0, position);
    const isRepeated = before.includes(last);
    const hasOther = separators.some((separator) => separator !== last);
    const isGrouping =
      (isRepeated && !hasOther) ||
      (isWhole && !hasOther && /^\d{1,3}[.,]\d{3}$/.test(value));
    // Groups have three digits, anything else is a typing error.
    const groups = isGrouping ? value : before;
    if (/[.,]/.test(groups) && !/^\d{1,3}([.,]\d{3})+$/.test(groups)) {
      return NaN;
    }
    value = isGrouping
      ? value.replace(/[.,]/g, "")
      : `${before.replace(/[.,]/g, "")}.${value.slice(position + 1)}`;
  }
  return /^(\d+\.?\d*|\.\d+)$/.test(value) ? Number(value) : NaN;
}

/** Return a date as YYYY-MM-DD in the time zone of the browser. */
export function toIsoDate(date) {
  const pad = (value) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/** Return the local midnight of a date in the format YYYY-MM-DD or YYYY-MM. */
export function fromIsoDate(text) {
  const [year, month, day = 1] = text.split("-").map(Number);
  return new Date(year, month - 1, day);
}

export class Formatter {
  /**
   * @param {object} locale hass.locale
   * @param {string} currency hass.config.currency
   */
  constructor(locale, currency) {
    this.language = locale.language;
    this.currency = currency;
    // Undefined leaves it to the language.
    this.isHour12 = { 12: true, 24: false }[locale.time_format];
    this.dateOrder = DATE_ORDERS[locale.date_format];
    this.useGrouping = locale.number_format !== "none";
    this.numberLocale =
      NUMBER_LOCALES[locale.number_format] ??
      (locale.number_format === "system"
        ? undefined
        : locale.number_format === "none"
          ? "en-US"
          : locale.language);
  }

  /** Format a number with a fixed number of decimals. */
  number(value, digits = 0) {
    if (value === null || value === undefined) {
      return MISSING;
    }
    return new Intl.NumberFormat(this.numberLocale, {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
      useGrouping: this.useGrouping,
    }).format(value);
  }

  /** Format a number for an input field: no grouping, no superfluous zeros. */
  input(value) {
    if (value === null || value === undefined) {
      return "";
    }
    return new Intl.NumberFormat(this.numberLocale, {
      maximumFractionDigits: 6,
      useGrouping: false,
    }).format(value);
  }

  unit(value, unit, digits = 0) {
    return value === null || value === undefined
      ? MISSING
      : `${this.number(value, digits)} ${unit}`;
  }

  money(value, digits = 2) {
    if (value === null || value === undefined) {
      return MISSING;
    }
    return new Intl.NumberFormat(this.numberLocale, {
      style: "currency",
      currency: this.currency,
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
      useGrouping: this.useGrouping,
    }).format(value);
  }

  /** Format a price per unit, for example 1,799 €/L. */
  price(value, unit, digits = 3) {
    return value === null || value === undefined
      ? MISSING
      : `${this.money(value, digits)}/${unit}`;
  }

  date(text) {
    const format = new Intl.DateTimeFormat(this.language, {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    });
    const date = fromIsoDate(text);
    if (!this.dateOrder) {
      return format.format(date);
    }
    const parts = format.formatToParts(date);
    const separator = parts.find((part) => part.type === "literal")?.value ?? "/";
    return this.dateOrder
      .map((type) => parts.find((part) => part.type === type).value)
      .join(separator);
  }

  /** Format the time of a moment, in the time zone of the device. */
  time(date) {
    return new Intl.DateTimeFormat(this.language, {
      hour: "2-digit",
      minute: "2-digit",
      hour12: this.isHour12,
    }).format(date);
  }

  /** Format a moment, in the time zone of the device. */
  dateTime(date) {
    return `${this.date(toIsoDate(date))}, ${this.time(date)}`;
  }

  /** Format a date without the year. */
  day(text) {
    return new Intl.DateTimeFormat(this.language, { day: "numeric", month: "numeric" }).format(
      fromIsoDate(text),
    );
  }

  /** Format the day of the week. */
  weekday(date) {
    return new Intl.DateTimeFormat(this.language, { weekday: "short" }).format(date);
  }

  /** Format a month in the format YYYY-MM. */
  month(text, style = "long") {
    return new Intl.DateTimeFormat(this.language, {
      month: style,
      ...(style === "long" && { year: "numeric" }),
    }).format(fromIsoDate(text));
  }
}
