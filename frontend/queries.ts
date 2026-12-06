import type { Api, Row } from "./api";
import { dueIn } from "./format";
import { t } from "./i18n";
import { dueSoon } from "./settings";

/*
 * The routes and reads that more than one screen uses. The offline cache takes its
 * routes from here too, so a screen and the cache always name the same address.
 */
export const routes = {
  products: "/api/objects/products",
  units: "/api/objects/quantity_units",
  locations: "/api/objects/locations",
  productGroups: "/api/objects/product_groups",
  recipes: "/api/objects/recipes",
  users: "/api/users",
  stockOverview: "/api/v2/stock/overview",
  shoppingLists: "/api/v2/shopping-lists",
  shoppingList: "/api/v2/shopping-lists/{shopping_list_id}",
  shoppingItems: "/api/v2/shopping-lists/items",
  /** One shopping item in Grocy's object store, followed by its id. */
  shoppingItem: "/api/objects/shopping_list",
} as const;

/** A list of rows from a compatibility route. */
export const getRows = (api: Api, path: string, signal?: AbortSignal) =>
  api.request<Row[]>(path, "GET", undefined, signal);

export const nutritionProposals = (api: Api, signal?: AbortSignal) =>
  api.v2("/api/v2/nutrition/proposals", { signal });

/** System configuration, read once per connection: currency, printers. */
const configs = new WeakMap<Api, Promise<Row>>();
export function systemConfig(api: Api): Promise<Row> {
  let found = configs.get(api);
  if (!found) {
    found = api.request<Row>("/api/system/config").catch((e) => {
      configs.delete(api);
      throw e;
    });
    configs.set(api, found);
  }
  return found;
}

/** The server's currency code; "" when it has none or the configuration cannot be read, so prices show as plain figures. */
export const currency = (api: Api) =>
  systemConfig(api).then(
    (config) => String(config.CURRENCY ?? ""),
    () => "",
  );

/** The shopping lists, and the items of one: `wanted` when it exists, else the first list. */
export async function shoppingList(api: Api, wanted: string, signal?: AbortSignal) {
  const lists = await api.v2(routes.shoppingLists, { signal });
  const id = lists.some((r) => String(r.id) === wanted) ? wanted : String(lists[0]?.id ?? "");
  const items = id
    ? ((await api.v2(routes.shoppingList, { params: { shopping_list_id: id }, signal }))
        .items as Row[])
    : [];
  return { lists, id, items };
}
export const isDone = (r: Row) => Number(r.done) === 1;

/**
 * Tasks, chores and batteries as one list: each row keeps its overview fields and adds
 * `kind`, the `date` it is due and the `place` shown beside it (assignee or device).
 */
export async function householdItems(
  api: Api,
  signal?: AbortSignal,
  includeDoneTasks = false,
): Promise<Row[]> {
  const [tasks, chores, batteries] = await Promise.all([
    api.v2("/api/v2/tasks/overview", { search: includeDoneTasks ? "?include_done=1" : "", signal }),
    api.v2("/api/v2/chores/overview", { signal }),
    api.v2("/api/v2/batteries/overview", { signal }),
  ]);
  const users: Row[] = chores.users ?? [];
  return [
    ...tasks.rows.map((r: Row) => ({
      ...r,
      kind: "tasks",
      date: r.due_date,
      place: r.assigned_name ?? "",
    })),
    ...chores.rows.map((r: Row) => ({
      ...r,
      id: r.chore_id,
      kind: "chores",
      date: r.next_estimated_execution_time,
      place: userName(users.find((u) => u.id === r.next_execution_assigned_to_user_id)),
    })),
    ...batteries.rows.map((r: Row) => ({
      ...r,
      kind: "batteries",
      // A battery has a charge date only when it has a charge interval.
      date: Number(r.charge_interval_days) > 0 ? r.next_estimated_charge_time : null,
      place: r.used_in ?? "",
    })),
  ];
}
/** Household work still open and due today or earlier. */
export const isDueToday = (r: Row) => !Number(r.done) && dueIn(r.date) <= 0;
/**
 * Books a stock action (`add`, `consume`, `open`, `inventory`, `transfer`) for a product.
 * Inventory sends the counted amount as `new_amount`. Returns the transaction id to
 * undo it with, or "" when the server gives none.
 */
export async function bookStock(
  api: Api,
  productId: unknown,
  action: string,
  amount: number,
  extra: Row = {},
): Promise<string> {
  const body = { [action === "inventory" ? "new_amount" : "amount"]: amount, ...extra };
  const result = await api.request<Row[] | null>(
    `/api/stock/products/${productId}/${action}`,
    "POST",
    body,
  );
  return String(result?.[0]?.transaction_id ?? "");
}
/** The routes that undo one stock transaction, chore execution or battery charge cycle by its id. */
export const undoTransaction = (id: unknown) => `/api/stock/transactions/${id}/undo`;
export const undoExecution = (id: unknown) => `/api/chores/executions/${id}/undo`;
export const undoCharge = (id: unknown) => `/api/batteries/charge-cycles/${id}/undo`;

/** Product ids on the server's due-soon, overdue, expired and below-minimum lists. */
type Volatile = {
  due: Set<number>;
  overdue: Set<number>;
  expired: Set<number>;
  missing: Set<number>;
};
/**
 * The server's volatile stock lists for the user's due-soon days. Null when the server
 * gives none; screens then judge by the best-before dates they hold.
 */
export async function stockVolatile(api: Api, signal?: AbortSignal): Promise<Volatile | null> {
  let found: Row;
  try {
    found = await api.request<Row>(
      `/api/stock/volatile?due_soon_days=${dueSoon("stock")}`,
      "GET",
      undefined,
      signal,
    );
  } catch (e) {
    if (signal?.aborted) throw e;
    return null;
  }
  if (!Array.isArray(found?.due_products)) return null;
  const ids = (key: string, field = "product_id") =>
    new Set<number>(((found[key] ?? []) as Row[]).map((r) => Number(r[field])));
  return {
    due: ids("due_products"),
    overdue: ids("overdue_products"),
    expired: ids("expired_products"),
    missing: ids("missing_products", "id"),
  };
}
export const inStock = (r: Row) => Number(r.amount) > 0;
/** Below its minimum stock amount (a product with a minimum of zero never is). */
export const belowMin = (r: Row) =>
  Number(r.min_stock_amount) > 0 && Number(r.amount) < Number(r.min_stock_amount);
/** In stock and due within the due-soon days, judged by the date alone. */
function dueSoonByDate(r: Row) {
  const days = dueIn(r.best_before_date);
  return inStock(r) && days >= 0 && days <= dueSoon("stock");
}
type Flag = keyof Volatile;
/**
 * Whether a product (a row with `product_id`) is due soon, overdue, expired or below
 * minimum. The server's volatile lists decide when they have loaded; until then the
 * row's dates and amounts do, and nothing counts as expired.
 */
export function stockFlags(r: Row, list: Volatile | null): Record<Flag, boolean> {
  if (list) {
    const id = Number(r.product_id);
    return {
      due: list.due.has(id),
      overdue: list.overdue.has(id),
      expired: list.expired.has(id),
      missing: list.missing.has(id),
    };
  }
  return {
    due: dueSoonByDate(r),
    overdue: inStock(r) && dueIn(r.best_before_date) < 0,
    expired: false,
    missing: belowMin(r),
  };
}
/** How many products carry `flag`: the size of the server's list, else counted from `rows`. */
export const flagCount = (rows: Row[], list: Volatile | null, flag: Flag) =>
  list ? list[flag].size : rows.filter((r) => stockFlags(r, null)[flag]).length;

/** How a user is named: the display name, else the username, else "User 3"; "" for no user. */
export const userName = (u?: Row | null) =>
  u ? String(u.display_name || u.username || t("User %s", u.id)) : "";

/** The signed-in user's id; null when the server does not say, so nothing is marked as yours. */
export async function currentUserId(api: Api, signal?: AbortSignal): Promise<number | null> {
  const me = await api
    .request<Row[] | Row>("/api/user", "GET", undefined, signal)
    .catch(() => null);
  const current = Array.isArray(me) ? me[0] : me;
  return current?.id == null ? null : Number(current.id);
}

/** The product a barcode belongs to (null when the answer names none) and its stock amount. */
export async function productByBarcode(api: Api, code: string) {
  const found = await api.request<Row>(
    `/api/stock/products/by-barcode/${encodeURIComponent(code)}`,
  );
  return {
    product: found?.product?.id ? (found.product as Row) : null,
    stockAmount: Number(found?.stock_amount ?? 0),
  };
}
