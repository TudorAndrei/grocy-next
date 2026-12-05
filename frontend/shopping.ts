import type { Api, Row } from "./api";
import { Unreachable } from "./errors";
import type { CachePolicy, Queued } from "./offline";
import { routes } from "./queries";

/*
 * Shopping keeps working offline: its lists, products and units stay readable from
 * the last answers, and a check, an amount or note change, a new item or a delete
 * that cannot reach the server waits in the connection's queue.
 */

/** True when `path` fills the route template (`{name}` matches one segment). */
function fills(template: string, path: string) {
  const a = template.split("/"),
    b = path.split("/");
  return a.length === b.length && a.every((part, i) => part.startsWith("{") || part === b[i]);
}
const kept = [routes.shoppingLists, routes.shoppingList, routes.products, routes.units];
const itemPath = (id: number | string) => `${routes.shoppingItem}/${id}`;

/** What the shopping screen reads offline, with queued item changes shown on a kept list. */
export const shoppingCache: CachePolicy = {
  cacheable: (path) => kept.some((route) => fills(route, path)),
  overlay(path, data, queued: readonly Queued[]) {
    const list = data as Row | null;
    if (!Array.isArray(list?.items)) return data;
    const listId = path.split("/").pop();
    let items: Row[] = list.items;
    for (const e of queued) {
      const body = (e.body ?? {}) as Row;
      if (e.method === "POST" && e.path === routes.shoppingItems && e.temp != null) {
        if (String(body.shopping_list_id ?? "") === listId)
          items = [...items, { ...body, id: e.temp, done: 0 }];
        continue;
      }
      if (!e.path.startsWith(`${routes.shoppingItem}/`)) continue;
      const id = Number(e.path.slice(routes.shoppingItem.length + 1));
      items =
        e.method === "DELETE"
          ? items.filter((r) => Number(r.id) !== id)
          : items.map((r) => (Number(r.id) === id ? { ...r, ...body } : r));
    }
    return { ...list, items };
  },
};

/**
 * Changes a check, an amount or a note of an item. With no connection, or while the
 * item's own create still waits, the change is queued and null returns.
 */
export async function saveItem(api: Api, id: number, body: Row) {
  const path = api.offline.resolvePath(itemPath(id));
  if (!api.offline.waitsForCreate(path))
    try {
      return await api.request(path, "PUT", body);
    } catch (e) {
      if (!(e instanceof Unreachable)) throw e;
    }
  await api.offline.enqueue({ method: "PUT", path, body });
  return null;
}

/** Deletes an item; with no connection the delete is queued and null returns. */
export async function removeItem(api: Api, id: number) {
  const path = api.offline.resolvePath(itemPath(id));
  if (!api.offline.waitsForCreate(path))
    try {
      return await api.request(path, "DELETE");
    } catch (e) {
      if (!(e instanceof Unreachable)) throw e;
    }
  await api.offline.enqueue({ method: "DELETE", path });
  return null;
}

/** Adds an item; with no connection it is queued under a temporary id and null returns. */
export async function addItem(api: Api, body: Row) {
  try {
    return await api.request(routes.shoppingItems, "POST", body);
  } catch (e) {
    if (!(e instanceof Unreachable)) throw e;
    await api.offline.enqueue({
      method: "POST",
      path: routes.shoppingItems,
      body,
      temp: api.offline.newTempId(),
    });
    return null;
  }
}
