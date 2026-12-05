import { signal, Storage } from "nsh";

/*
 * Offline shopping. Two parts, both reached through Api (api.ts):
 *  - the last shopping data read from the server is cached in NSH Storage;
 *  - a check, an amount or note change, a new item or a delete that fails because
 *    the server is unreachable is queued and replayed in order when the
 *    connection returns. Queued changes show on the cached list.
 * An item made offline gets a temporary negative id. When its create replays, the
 * real id replaces the temporary one in the changes still waiting.
 * The API key is never stored: entries hold a method, a path and a body only.
 * Storage is the app's key-value store on this device; it is not encrypted, so
 * the cache holds shopping and product records the server already shows.
 */

/** The server could not be reached (no route, timeout, blocked origin). */
export class Unreachable extends Error {}

export type Queued = {
  id: number;
  method: string;
  path: string;
  body?: unknown;
  /** The temporary item id this create stands for. */
  temp?: number;
};
export type Sender = (entry: Queued) => Promise<unknown>;

const queueKey = "grocy.offline.queue";
const cachePrefix = "grocy.offline.cache:";
/** Paths whose last response is kept for reading while offline. */
const cacheable = [
  /^\/api\/v2\/shopping-lists(\/\d+)?$/,
  /^\/api\/objects\/(products|quantity_units)$/,
];

let entries: Queued[] = [];
let scope = "";
let nextId = 1;
let nextTemp = -1;
const real = new Map<number, number>();
let flushing: Promise<{ sent: number; remaining: number }> | null = null;
let failedAt = 0;
/** Queued changes waiting for the server (reactive). */
export const pending = signal(0);
/** True while a screen shows saved data instead of the server's (reactive). */
export const stale = signal(false);
/** What the server refused when a queued change was replayed, if anything. */
export const rejected = signal("");

const tempSegment = /\/(-\d+)(?=\/|\?|$)/g;
/** Swaps temporary item ids in a path for the real ids the server gave them. */
export const resolvePath = (path: string) =>
  path.replace(tempSegment, (m, t) => (real.has(Number(t)) ? `/${real.get(Number(t))}` : m));
/** True while a path still names an item whose create has not reached the server. */
export const waitsForCreate = (path: string) => /\/-\d+(?=\/|\?|$)/.test(resolvePath(path));
/** A new temporary id for an item made offline. */
export const newTempId = () => nextTemp--;

export const isCacheable = (path: string) => cacheable.some((r) => r.test(path));
/** The queued changes, oldest first. */
export const queued = (): readonly Queued[] => entries;

async function save() {
  try {
    const all = JSON.parse((await Storage.getItem(queueKey)) ?? "{}");
    if (entries.length) all[scope] = entries;
    else delete all[scope];
    await Storage.setItem(queueKey, JSON.stringify(all));
  } catch {
    // The queue still works in memory when storage refuses.
  }
}

/** Loads the saved queue of one server. Call it once per connection. */
export async function restore(server: string) {
  scope = server;
  try {
    const all = JSON.parse((await Storage.getItem(queueKey)) ?? "{}");
    const saved: Queued[] = Array.isArray(all[server]) ? all[server] : [];
    // Entries made before the load finished stay behind the saved ones.
    entries = [...saved, ...entries.filter((e) => !saved.some((s) => s.id === e.id))];
    nextId = entries.reduce((n, e) => Math.max(n, e.id + 1), nextId);
    nextTemp = entries.reduce((n, e) => Math.min(n, (e.temp ?? 0) - 1), nextTemp);
  } catch {
    entries = [];
  }
  pending.set(entries.length);
}

/** Adds one change at the end of the queue and saves it. */
export async function enqueue(entry: Omit<Queued, "id">) {
  entries = [...entries, { ...entry, id: nextId++ }];
  pending.set(entries.length);
  await save();
}

/**
 * Sends the queue in order with `send`. It stops at the first change that cannot
 * reach the server and keeps it and the rest. A change the server refuses is
 * dropped, so one bad entry never blocks the others, and its message shows in
 * `rejected`. Calls made while a flush runs share that flush.
 */
export function flush(send: Sender) {
  flushing ??= (async () => {
    let sent = 0;
    try {
      while (entries.length) {
        const head = entries[0];
        const path = resolvePath(head.path);
        try {
          // A change to an item whose create was refused has nothing to change.
          if (!waitsForCreate(path)) {
            const result = await send({ ...head, path });
            sent++;
            const id = Number((result as { id?: unknown } | null)?.id);
            if (head.temp != null && Number.isFinite(id)) real.set(head.temp, id);
          }
        } catch (e) {
          if (e instanceof Unreachable) {
            failedAt = Date.now();
            break;
          }
          rejected.set(e instanceof Error ? e.message : String(e));
        }
        entries = entries.slice(1).map((e) => ({ ...e, path: resolvePath(e.path) }));
        pending.set(entries.length);
        await save();
      }
    } finally {
      flushing = null;
    }
    return { sent, remaining: entries.length };
  })();
  return flushing;
}

/** True when a change waits and the server did not fail a moment ago. */
export const shouldFlush = () => entries.length > 0 && Date.now() - failedAt > 5000;

export async function cacheWrite(path: string, data: unknown) {
  try {
    await Storage.setItem(`${cachePrefix}${scope}${path}`, JSON.stringify(data));
  } catch {
    // A full or blocked store only loses the offline copy.
  }
}

export async function cacheRead(path: string): Promise<unknown | undefined> {
  try {
    const text = await Storage.getItem(`${cachePrefix}${scope}${path}`);
    return text == null ? undefined : JSON.parse(text);
  } catch {
    return undefined;
  }
}

const createPath = "/api/v2/shopping-lists/items";

/** Shows queued changes on a cached list so the screen matches what the user did. */
export function overlayQueue(path: string, data: any) {
  if (!Array.isArray(data?.items)) return data;
  const listId = /\/shopping-lists\/(\d+)$/.exec(path)?.[1];
  let items: any[] = data.items;
  for (const e of entries) {
    const body = (e.body ?? {}) as any;
    if (e.method === "POST" && e.path === createPath && e.temp != null) {
      if (String(body.shopping_list_id ?? "") === listId)
        items = [...items, { ...body, id: e.temp, done: 0 }];
      continue;
    }
    const m = /^\/api\/objects\/shopping_list\/(-?\d+)$/.exec(e.path);
    if (!m) continue;
    items =
      e.method === "DELETE"
        ? items.filter((r) => Number(r.id) !== Number(m[1]))
        : items.map((r) => (Number(r.id) === Number(m[1]) ? { ...r, ...body } : r));
  }
  return { ...data, items };
}
