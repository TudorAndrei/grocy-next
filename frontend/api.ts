import {
  cacheRead,
  cacheWrite,
  enqueue,
  flush,
  isCacheable,
  newTempId,
  overlayQueue,
  resolvePath,
  restore,
  shouldFlush,
  stale,
  waitsForCreate,
} from "./offline";
import { Unreachable } from "./errors";
import { t } from "./i18n";
import type { paths } from "./generated/server";
/** The client sends Grocy's public contract; all domain decisions stay on the server. */
export type Row = Record<string, any>;
/** The extension routes of this server, as the generated OpenAPI document describes them. */
export type V2Path = Extract<keyof paths, `/api/v2/${string}`>;
type V2Method<P extends V2Path> = Extract<keyof paths[P], "get" | "post" | "put" | "delete">;
type JsonContent<R> = R extends { content: { "application/json": infer B } } ? B : never;
type Operation<P extends V2Path, M extends keyof paths[P]> = Exclude<paths[P][M], undefined>;
/** The JSON answer of a v2 route; routes that answer without a body give `null`. */
export type V2Response<P extends V2Path, M extends V2Method<P> = Extract<V2Method<P>, "get">> =
  Operation<P, M> extends { responses: infer R }
    ? R extends { 200: infer Ok }
      ? JsonContent<Ok>
      : R extends { 201: infer Created }
        ? JsonContent<Created>
        : null
    : never;
/** The JSON body a v2 route accepts. */
export type V2Body<P extends V2Path, M extends V2Method<P>> =
  Operation<P, M> extends {
    requestBody: { content: { "application/json": infer B } };
  }
    ? B
    : never;
/** How long a request may take before the server counts as unreachable. */
const timeoutSeconds = 20;

/** A response body as JSON; null when it is empty or is not JSON. */
async function json(response: Response): Promise<{ text: string; data: any }> {
  const text = await response.text();
  try {
    return { text, data: text ? JSON.parse(text) : null };
  } catch {
    return { text, data: null };
  }
}

export class Api {
  readonly base: string;
  constructor(
    base: string,
    private key: string,
    private onUnauthorized?: () => void,
  ) {
    const url = new URL(base.trim());
    if (
      !["http:", "https:"].includes(url.protocol) ||
      url.username ||
      url.password ||
      url.search ||
      url.hash
    )
      throw new Error(
        t("Enter an HTTP or HTTPS server URL without credentials, a query, or a fragment."),
      );
    this.base = url.href.replace(/\/+$/, "");
    if (!key.trim()) throw new Error(t("Enter your API key."));
    void restore(this.base);
  }
  /** Replays queued offline changes in order; it stops while the server is unreachable. */
  sync() {
    return flush((e) => this.exchange(e.path, e.method, e.body));
  }
  /**
   * Reads and writes as the server answers, with two offline aids: the last response
   * of shopping reads is kept and served when the server is unreachable, and queued
   * changes are replayed before the next request once the server answers again.
   */
  async request<T = any>(
    path: string,
    method = "GET",
    body?: unknown,
    signal?: AbortSignal,
  ): Promise<T> {
    path = resolvePath(path);
    if (shouldFlush()) await this.sync().catch(() => {});
    const cached = method === "GET" && isCacheable(path);
    try {
      const data = await this.exchange<T>(path, method, body, signal);
      if (cached) {
        stale.set(false);
        void cacheWrite(path, data);
      }
      return data;
    } catch (e) {
      if (cached && e instanceof Unreachable) {
        const copy = await cacheRead(path);
        if (copy !== undefined) {
          stale.set(true);
          return overlayQueue(path, copy) as T;
        }
      }
      throw e;
    }
  }
  private async exchange<T = any>(
    path: string,
    method = "GET",
    body?: unknown,
    signal?: AbortSignal,
  ): Promise<T> {
    // Grocy's POST routes refuse a request without a JSON body.
    if (method === "POST" && body === undefined) body = {};
    const response = await this.raw(
      path,
      body === undefined
        ? { method }
        : {
            method,
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          },
      signal,
    );
    const { text, data } = await json(response);
    if (text && data === null)
      throw new Error(t("The server returned an unexpected response. Check the server URL."));
    return data as T;
  }
  /** A request with the API key whose body and response stay as they are (files, pictures). */
  async raw(path: string, init: RequestInit = {}, signal?: AbortSignal): Promise<Response> {
    let response: Response;
    try {
      response = await fetch(`${this.base}${path}`, {
        ...init,
        signal: signal
          ? AbortSignal.any([signal, AbortSignal.timeout(timeoutSeconds * 1000)])
          : AbortSignal.timeout(timeoutSeconds * 1000),
        headers: {
          ...(init.headers as Record<string, string> | undefined),
          "GROCY-API-KEY": this.key.trim(),
        },
      });
    } catch (e) {
      // The caller cancelled: pass the abort through untouched.
      if (signal?.aborted) throw e;
      if ((e as Error)?.name === "TimeoutError")
        throw new Unreachable(
          t(
            "%s didn't respond within %s seconds. Check the server and try again.",
            this.base,
            timeoutSeconds,
          ),
          { cause: e },
        );
      // Browsers report a stopped server and a blocked origin (CORS) the same way.
      throw new Unreachable(
        t(
          "Can't reach %s. Check that the server is running at this address and allows requests from this page.",
          this.base,
        ),
        { cause: e },
      );
    }
    if (!response.ok) {
      const { data } = await json(response);
      if (response.status === 401) this.onUnauthorized?.();
      const detail = data?.message ?? data?.detail ?? data?.error_message;
      throw new Error(
        response.status === 401
          ? t("API key rejected. Check your connection settings.")
          : typeof detail === "string"
            ? detail
            : Array.isArray(detail)
              ? detail.map((d: Row) => `${d.loc?.join(".")}: ${d.msg}`).join("; ")
              : t("Request failed (%s).", response.status),
      );
    }
    return response;
  }
  /**
   * An address the system browser can open for a file. A browser cannot send the key
   * as a header, so the server signs a link for this exact path that stops working
   * after a minute. The key itself never appears in an address.
   */
  async downloadUrl(path: string): Promise<string> {
    const link = await this.v2("/api/v2/download-links", { method: "post", body: { path } });
    if (typeof link?.url !== "string") throw new Error(t("The server returned no download link."));
    return `${this.base}${link.url}`;
  }
  async save(entity: string, body: Row, id?: number) {
    const path = resolvePath(`/api/objects/${entity}${id == null ? "" : `/${id}`}`);
    // Only a check, an amount or a note of a shopping item waits for the connection.
    const queueable =
      entity === "shopping_list" &&
      id != null &&
      Object.keys(body).every((k) => ["done", "amount", "note"].includes(k));
    // An item still waiting for its create cannot be sent yet: queue behind it.
    if (queueable && waitsForCreate(path)) {
      await enqueue({ method: "PUT", path, body });
      return null;
    }
    try {
      return await this.request(path, id == null ? "POST" : "PUT", body);
    } catch (e) {
      if (!queueable || !(e instanceof Unreachable)) throw e;
      await enqueue({ method: "PUT", path, body });
      return null;
    }
  }
  /** Deletes a shopping item; with no connection the delete is queued and null returns. */
  async removeShoppingItem(id: number) {
    const path = resolvePath(`/api/objects/shopping_list/${id}`);
    if (!waitsForCreate(path))
      try {
        return await this.request(path, "DELETE");
      } catch (e) {
        if (!(e instanceof Unreachable)) throw e;
      }
    await enqueue({ method: "DELETE", path });
    return null;
  }
  /** Adds a shopping item; with no connection it is queued under a temporary id and null returns. */
  async addShoppingItem(body: Row) {
    const path = "/api/v2/shopping-lists/items";
    try {
      return await this.request(path, "POST", body);
    } catch (e) {
      if (!(e instanceof Unreachable)) throw e;
      await enqueue({ method: "POST", path, body, temp: newTempId() });
      return null;
    }
  }
  /**
   * A typed request to an extension route: `route` is the OpenAPI path template, `params`
   * fill its `{name}` placeholders and `search` is a ready query string ("?a=1" or "").
   * The request itself is the same one `request` sends.
   */
  v2<P extends V2Path, M extends V2Method<P> = Extract<V2Method<P>, "get">>(
    route: P,
    options: {
      method?: M;
      params?: Record<string, string | number>;
      search?: string;
      body?: V2Body<P, M>;
      signal?: AbortSignal;
    } = {},
  ): Promise<V2Response<P, M>> {
    const path = route.replace(/\{(\w+)\}/g, (_, name: string) =>
      encodeURIComponent(String(options.params?.[name])),
    );
    return this.request<V2Response<P, M>>(
      `${path}${options.search ?? ""}`,
      (options.method ?? "get").toUpperCase(),
      options.body,
      options.signal,
    );
  }
}
export function positive(value: string, allowZero = false): number {
  const amount = Number(value);
  if (!value.trim() || !Number.isFinite(amount) || (allowZero ? amount < 0 : amount <= 0))
    throw new Error(
      allowZero ? t("Enter a quantity of zero or more.") : t("Enter a quantity greater than zero."),
    );
  return amount;
}
export function plain(value: unknown): string {
  return String(value ?? "")
    .replace(/<[^>]*>/g, " ")
    .replace(/&nbsp;/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ")
    .trim();
}
