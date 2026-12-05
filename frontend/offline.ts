import { signal, Storage } from "nsh";

/*
 * Offline shopping. Two parts, both reached through Api (api.ts):
 *  - the last shopping data read from the server is cached in NSH Storage;
 *  - a check or uncheck that fails because the server is unreachable is queued
 *    and replayed in order when the connection returns.
 * The API key is never stored: entries hold a method, a path and a body only.
 * Storage is the app's key-value store on this device; it is not encrypted, so
 * the cache holds shopping and product records the server already shows.
 */

/** The server could not be reached (no route, timeout, blocked origin). */
export class Unreachable extends Error {}

export type Queued = { id: number; method: string; path: string; body?: unknown };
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
let flushing: Promise<{ sent: number; remaining: number }> | null = null;
let failedAt = 0;
/** Queued changes waiting for the server (reactive). */
export const pending = signal(0);
/** True while a screen shows saved data instead of the server's (reactive). */
export const stale = signal(false);
/** What the server refused when a queued change was replayed, if anything. */
export const rejected = signal("");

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
        try {
          await send(head);
          sent++;
        } catch (e) {
          if (e instanceof Unreachable) {
            failedAt = Date.now();
            break;
          }
          rejected.set(e instanceof Error ? e.message : String(e));
        }
        entries = entries.slice(1);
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

/** Shows queued checks on a cached list so the screen matches what the user did. */
export function overlayChecks(path: string, data: any) {
  if (!Array.isArray(data?.items)) return data;
  const done = new Map<number, unknown>();
  for (const e of entries) {
    const m = /^\/api\/objects\/shopping_list\/(\d+)$/.exec(e.path);
    if (m) done.set(Number(m[1]), (e.body as any)?.done);
  }
  return {
    ...data,
    items: data.items.map((r: any) =>
      done.has(Number(r.id)) ? { ...r, done: done.get(Number(r.id)) } : r,
    ),
  };
}
