import { signal } from "nsh";
import { Api, type Row } from "./api";

/** The user settings this client reads, with Grocy's own defaults. */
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

/** The signed-in user's settings as the server last reported them. */
export const prefs = signal<Row>({});

function read(key: SettingKey): unknown {
  const value = prefs()[key];
  return value == null || value === "" ? defaults[key] : value;
}
/** A whole number of days or an amount; a stored value that is not a number gives the default. */
export function numberSetting(key: SettingKey): number {
  const value = Number(read(key));
  return Number.isFinite(value) && value >= 0 ? value : Number(defaults[key]);
}
export function flag(value: unknown): boolean {
  return value === true || ["1", "true", "on"].includes(String(value).toLowerCase());
}
export function flagSetting(key: SettingKey): boolean {
  return flag(read(key));
}

export type DueKind = "stock" | "chores" | "batteries" | "tasks";
/** How many days ahead counts as "due soon" for stock, chores, batteries or tasks. */
export function dueSoon(kind: DueKind): number {
  return numberSetting(`${kind}_due_soon_days`);
}
/** One tap of "Use" takes the product's quick amount, or the user's default. */
export function consumeAmount(row: Row): number {
  return Number(row.quick_consume_amount) || numberSetting("stock_default_consume_amount") || 1;
}

/** Reads the settings once; the screens keep Grocy's defaults when the server cannot answer. */
export async function loadPrefs(api: Api, abort?: AbortSignal): Promise<void> {
  try {
    const found = await api.request<Row>("/api/user/settings", "GET", undefined, abort);
    if (found && typeof found === "object" && !abort?.aborted) prefs.set(found);
  } catch {
    // The defaults stay in force.
  }
}
export async function savePref(api: Api, key: string, value: unknown): Promise<void> {
  await api.request(`/api/user/settings/${encodeURIComponent(key)}`, "PUT", { value });
  prefs.set({ ...prefs(), [key]: value });
}
export async function resetPref(api: Api, key: string): Promise<void> {
  await api.request(`/api/user/settings/${encodeURIComponent(key)}`, "DELETE");
  const { [key]: _gone, ...rest } = prefs();
  prefs.set(rest);
}
