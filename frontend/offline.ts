import { signal, Storage } from "nsh";
import { message, Unreachable } from "./errors";
import { storageKeys } from "./storage";

/*
 * Work while the server is unreachable. Each connection (Api) owns one queue:
 *  - reads its cache policy names keep their last answer in NSH Storage;
 *  - writes that fail because the server is unreachable can be queued, and are
 *    replayed in order when the connection returns. The policy shows queued
 *    changes on cached answers.
 * An item made offline gets a temporary negative id. When its create replays, the
 * real id replaces the temporary one in the changes still waiting.
 * The API key is never stored: entries hold a method, a path and a body only.
 * Storage is not encrypted, so the cache holds only records the server already shows.
 */

export type Queued = {
  id: number;
  method: string;
  path: string;
  body?: unknown;
  /** The temporary item id this create stands for. */
  temp?: number;
};
type Sender = (entry: Queued) => Promise<unknown>;
/** Which reads are kept for offline use, and how queued changes show on a kept answer. */
export type CachePolicy = {
  cacheable: (path: string) => boolean;
  overlay: (path: string, data: unknown, queued: readonly Queued[]) => unknown;
};

/** A temporary id as a path segment: "/-3". */
const tempId = /\/(-\d+)(?=\/|\?|$)/;
const tempIds = new RegExp(tempId.source, "g");

export class OfflineQueue {
  /** Queued changes waiting for the server. */
  readonly pending = signal(0);
  /** True while a screen shows saved data instead of the server's. */
  readonly stale = signal(false);
  /** What the server refused when a queued change was replayed, if anything. */
  readonly rejected = signal("");
  private entries: Queued[] = [];
  private nextId = 1;
  private nextTemp = -1;
  private readonly real = new Map<number, number>();
  private flushing: Promise<{ sent: number; remaining: number }> | null = null;
  private failedAt = 0;

  constructor(
    private readonly scope: string,
    private readonly policy?: CachePolicy,
  ) {}

  /** Swaps temporary item ids in a path for the real ids the server gave them. */
  resolvePath(path: string) {
    return path.replace(tempIds, (m, t) =>
      this.real.has(Number(t)) ? `/${this.real.get(Number(t))}` : m,
    );
  }
  /** True while a path still names an item whose create has not reached the server. */
  waitsForCreate(path: string) {
    return tempId.test(this.resolvePath(path));
  }
  newTempId() {
    return this.nextTemp--;
  }

  private async save() {
    try {
      const all = JSON.parse((await Storage.getItem(storageKeys.queue)) ?? "{}");
      if (this.entries.length) all[this.scope] = this.entries;
      else delete all[this.scope];
      await Storage.setItem(storageKeys.queue, JSON.stringify(all));
    } catch {
      // The queue still works in memory when storage refuses.
    }
  }

  /** Loads this server's saved queue. The connection calls it once, before its first request. */
  async restore() {
    try {
      const all = JSON.parse((await Storage.getItem(storageKeys.queue)) ?? "{}");
      this.entries = Array.isArray(all[this.scope]) ? all[this.scope] : [];
    } catch {
      this.entries = [];
    }
    this.nextId = this.entries.reduce((n, e) => Math.max(n, e.id + 1), this.nextId);
    this.nextTemp = this.entries.reduce((n, e) => Math.min(n, (e.temp ?? 0) - 1), this.nextTemp);
    this.pending.set(this.entries.length);
  }

  /** Adds one change at the end of the queue and saves it. */
  async enqueue(entry: Omit<Queued, "id">) {
    this.entries = [...this.entries, { ...entry, id: this.nextId++ }];
    this.pending.set(this.entries.length);
    await this.save();
  }

  /**
   * Sends the queue in order with `send`. It stops at the first change that cannot
   * reach the server and keeps it and the rest. A change the server refuses is
   * dropped, so one bad entry never blocks the others, and its message shows in
   * `rejected`. Calls made while a flush runs share that flush.
   */
  flush(send: Sender) {
    this.flushing ??= (async () => {
      let sent = 0;
      try {
        while (this.entries.length) {
          const head = this.entries[0];
          const path = this.resolvePath(head.path);
          try {
            // A change to an item whose create was refused has nothing to change.
            if (!this.waitsForCreate(path)) {
              const result = await send({ ...head, path });
              sent++;
              const id = Number((result as { id?: unknown } | null)?.id);
              if (head.temp != null && Number.isFinite(id)) this.real.set(head.temp, id);
            }
          } catch (e) {
            if (e instanceof Unreachable) {
              this.failedAt = Date.now();
              break;
            }
            this.rejected.set(message(e));
          }
          this.entries = this.entries
            .slice(1)
            .map((e) => ({ ...e, path: this.resolvePath(e.path) }));
          this.pending.set(this.entries.length);
          await this.save();
        }
      } finally {
        this.flushing = null;
      }
      return { sent, remaining: this.entries.length };
    })();
    return this.flushing;
  }

  /** True when a change waits and the server did not fail a moment ago. */
  shouldFlush() {
    return this.entries.length > 0 && Date.now() - this.failedAt > 5000;
  }

  cacheable(path: string) {
    return this.policy?.cacheable(path) ?? false;
  }
  /** Keeps a fresh answer of a cacheable read. */
  async remember(path: string, data: unknown) {
    this.stale.set(false);
    try {
      await Storage.setItem(`${storageKeys.cache}${this.scope}${path}`, JSON.stringify(data));
    } catch {
      // A full or blocked store only loses the offline copy.
    }
  }
  /** The kept answer of a read, with queued changes shown on it; undefined when none is kept. */
  async recall(path: string): Promise<unknown> {
    let copy: unknown;
    try {
      const text = await Storage.getItem(`${storageKeys.cache}${this.scope}${path}`);
      copy = text == null ? undefined : JSON.parse(text);
    } catch {
      copy = undefined;
    }
    if (copy === undefined) return undefined;
    this.stale.set(true);
    return this.policy ? this.policy.overlay(path, copy, this.entries) : copy;
  }
}
