import type { Row } from "./api";
import { dateLocale, formatDate, t, tn } from "./i18n";

/*
 * How the client writes dates, amounts, money and units, and how it reads Grocy's
 * sentinel values. Every screen formats through these, so one rule holds everywhere.
 */

/** The date the server stores for "never" (best before, API key expiry). */
export const NEVER = "2999-12-31";
/** Grocy reads every year from 2888 on as "never"; older data holds other such years. */
export const isNever = (value: string) => value.slice(0, 4) >= "2888";

/** A calendar day at noon, so a time zone or daylight saving change never moves it to another day. */
export const noon = (value: string) => new Date(value.slice(0, 10) + "T12:00:00");

/** English dates read "6 Nov"; other languages follow their own order. */
const english = "en-GB";

export function dateISO(date = new Date()): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}
export function addDays(value: string, days: number): string {
  const date = noon(value);
  date.setDate(date.getDate() + days);
  return dateISO(date);
}
/** "6 Nov". */
export function shortDate(value: string): string {
  return formatDate(noon(value), { day: "numeric", month: "short" }, english);
}
/** "6 Nov 2026". */
export function fullDate(value: string): string {
  return formatDate(noon(value), { day: "numeric", month: "short", year: "numeric" }, english);
}
/** "6 Nov" this year, "12 Jan 2027" otherwise. */
export function calendarDate(value: string): string {
  return noon(value).getFullYear() === new Date().getFullYear()
    ? shortDate(value)
    : fullDate(value);
}
/** "Monday", or with `long` "Monday 6 Nov". */
export function weekday(value: string, long = false): string {
  return formatDate(
    noon(value),
    long ? { weekday: "long", day: "numeric", month: "short" } : { weekday: "long" },
    english,
  );
}
/** "3 Nov 14:20", or the date alone when only the day is tracked. */
export function when(value: unknown, dateOnly = false): string {
  const text = String(value ?? "");
  if (!text) return "";
  const time = text.slice(11, 16);
  return dateOnly || !time || time === "00:00" ? shortDate(text) : `${shortDate(text)} ${time}`;
}

/** Days from today to a date; null when there is no date or it means "never". */
export function dueDays(value?: string | null): number | null {
  if (!value || isNever(value)) return null;
  const d = noon(value).getTime();
  return Number.isFinite(d) ? Math.round((d - noon(dateISO()).getTime()) / 86400000) : null;
}
/** Days from today to a date, for sorting and thresholds: no date counts as never due. */
export const dueIn = (value?: string | null) => dueDays(value) ?? Infinity;

export type DueLevel = "overdue" | "soon" | "later";
/** A due date `days` away: overdue before today, soon within `soon` days, later after; null with no date. */
export function dueLevel(days: number | null, soon: number): DueLevel | null {
  if (days == null) return null;
  return days < 0 ? "overdue" : days <= soon ? "soon" : "later";
}

/** "in 2 days", "3 days ago", "today", "in 2 months". */
export function relativeDays(days: number): string {
  if (days === 0) return t("today");
  if (days === 1) return t("tomorrow");
  if (days === -1) return t("yesterday");
  const a = Math.abs(days);
  const span =
    a < 45
      ? tn("%s day", "%s days", a, a)
      : a < 730
        ? tn("%s month", "%s months", Math.round(a / 30.4), Math.round(a / 30.4))
        : tn("%s year", "%s years", Math.round(a / 365), Math.round(a / 365));
  return days < 0 ? t("%s ago", span) : t("in %s", span);
}
/** "2 days overdue", "Due today", "Due in 3 days", else the date. */
export function dueLabel(value: string | null | undefined, soon: number): string {
  const days = dueDays(value);
  if (days == null) return "";
  return days < 0
    ? tn("%s day overdue", "%s days overdue", Math.abs(days), Math.abs(days))
    : days === 0
      ? t("Due today")
      : days === 1
        ? t("Due tomorrow")
        : days <= soon
          ? t("Due in %s days", days)
          : shortDate(value!);
}

/** "6", "0.5", "1.2345": an amount with up to four decimals (Grocy's default) and no trailing zeros. */
export function figure(value: unknown): string {
  const n = Number(value);
  return Number.isFinite(n) ? String(Number(n.toFixed(4))) : String(value ?? "");
}
/** "€2.50" with a currency code, "2.50" without; a missing price is a dash. */
export function money(value: unknown, currency = ""): string {
  const n = Number(value);
  if (value == null || value === "" || !Number.isFinite(n)) return "—";
  try {
    if (currency) return n.toLocaleString(dateLocale(), { style: "currency", currency });
  } catch {
    // An unknown currency code falls back to a plain figure.
  }
  return n.toLocaleString(dateLocale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export const findUnit = (units: Row[] | undefined, id: unknown) =>
  units?.find((u) => String(u.id) === String(id));
/** A quantity unit's name: singular for one, plural for any other amount. */
export function unitName(unit: Row | undefined, amount = 1): string {
  if (!unit) return "";
  return String((Math.abs(amount) === 1 ? unit.name : unit.name_plural || unit.name) ?? "");
}
/** "1.5 packs": the amount with the unit it is counted in. */
export function quantity(amount: unknown, unit?: Row): string {
  return [figure(amount), unitName(unit, Number(amount))].filter(Boolean).join(" ");
}

/** Grocy's yes/no values: true, 1, "1", "true" or "on". */
export function truthy(value: unknown): boolean {
  return value === true || ["1", "true", "on"].includes(String(value).toLowerCase());
}

/** A typed quantity as a number; a blank, non-numeric, negative or (unless allowed) zero value fails. */
export function positive(value: string, allowZero = false): number {
  const amount = Number(value);
  if (!value.trim() || !Number.isFinite(amount) || (allowZero ? amount < 0 : amount <= 0))
    throw new Error(
      allowZero ? t("Enter a quantity of zero or more.") : t("Enter a quantity greater than zero."),
    );
  return amount;
}
/** HTML as one line of plain text. */
export function plain(value: unknown): string {
  return String(value ?? "")
    .replace(/<[^>]*>/g, " ")
    .replace(/&nbsp;/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ")
    .trim();
}
