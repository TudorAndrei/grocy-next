import { signal } from "nsh";
import type { Api, Row } from "./api";
import { truthy } from "./format";

/** The user settings this client reads and edits, with Grocy's own defaults. */
export const defaults = {
  stock_due_soon_days: 5,
  chores_due_soon_days: 5,
  batteries_due_soon_days: 5,
  tasks_due_soon_days: 5,
  chores_overview_swap_tracking_buttons: false,
  shopping_list_auto_add_below_min_stock_amount_list_id: 1,
  stock_default_consume_amount: 1,
} as const;
export type SettingKey = keyof typeof defaults;
/** The language setting; empty means the server chooses. */
export const localeKey = "locale";

/** The signed-in user's settings as the server last reported them; written only here. */
const prefs = signal<Row>({});
export const userSettings = () => prefs();

function read(key: SettingKey): unknown {
  const value = prefs()[key];
  return value == null || value === "" ? defaults[key] : value;
}
/** A whole number of days or an amount; a stored value that is not a number gives the default. */
export function numberSetting(key: SettingKey): number {
  const value = Number(read(key));
  return Number.isFinite(value) && value >= 0 ? value : Number(defaults[key]);
}
export function flagSetting(key: SettingKey): boolean {
  return truthy(read(key));
}

export const dueKinds = ["stock", "chores", "batteries", "tasks"] as const;
export type DueKind = (typeof dueKinds)[number];
export const dueSoonKey = (kind: DueKind) => `${kind}_due_soon_days` as const;
/** How many days ahead counts as "due soon" for stock, chores, batteries or tasks. */
export function dueSoon(kind: DueKind): number {
  return numberSetting(dueSoonKey(kind));
}
/** One tap of "Use" takes the product's quick amount, or the user's default. */
export function consumeAmount(row: Row): number {
  return Number(row.quick_consume_amount) || numberSetting("stock_default_consume_amount") || 1;
}

/**
 * Reads the user's settings and gives them back, so a caller that needs them next
 * (the language catalog) gets them directly. When the server cannot answer, the
 * settings read before stay in force, and before any read Grocy's defaults do.
 */
export async function loadPrefs(api: Api, abort?: AbortSignal): Promise<Row> {
  try {
    const found = await api.request<Row>("/api/user/settings", "GET", undefined, abort);
    if (found && typeof found === "object" && !abort?.aborted) prefs.set(found);
  } catch {
    // The settings in force stay.
  }
  return prefs();
}
type Key = SettingKey | typeof localeKey;
export async function savePref(api: Api, key: Key, value: unknown): Promise<void> {
  await api.request(`/api/user/settings/${encodeURIComponent(key)}`, "PUT", { value });
  prefs.set({ ...prefs(), [key]: value });
}
export async function resetPref(api: Api, key: Key): Promise<void> {
  await api.request(`/api/user/settings/${encodeURIComponent(key)}`, "DELETE");
  const { [key]: _gone, ...rest } = prefs();
  prefs.set(rest);
}
