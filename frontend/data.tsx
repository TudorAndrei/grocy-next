import { cleanup, signal, View } from "nsh";
import { Action, Note } from "./ui";
import { t, tr, type Msg } from "./i18n";
import { message } from "./errors";

/** The reloads of every mounted screen's data, so a change made elsewhere can refresh them all. */
const mounted = new Set<() => void>();
export function reloadAll() {
  for (const reload of mounted) reload();
}

/** Told after every successful write this client makes. */
const writes = new Set<() => void>();
/** Calls `listener` after each successful write while the calling component stays mounted. */
export function onWrite(listener: () => void) {
  writes.add(listener);
  cleanup(() => writes.delete(listener));
}

/** A request belongs to the mounted screen; old results never replace a newer load. */
export function remote<T>(load: (signal: AbortSignal) => Promise<T>) {
  const data = signal<T | null>(null),
    error = signal(""),
    loading = signal(true);
  let controller: AbortController | undefined;
  let alive = true;
  async function refresh() {
    if (!alive) return;
    controller?.abort();
    const current = new AbortController();
    controller = current;
    loading.set(true);
    error.set("");
    try {
      const result = await load(current.signal);
      if (!current.signal.aborted) data.set(result);
    } catch (e) {
      if (!current.signal.aborted) error.set(message(e));
    } finally {
      if (!current.signal.aborted) loading.set(false);
    }
  }
  const reload = () => {
    void refresh();
  };
  mounted.add(reload);
  cleanup(() => {
    alive = false;
    mounted.delete(reload);
    controller?.abort();
  });
  void refresh();
  /** The last load finished without an error. */
  const loaded = () => !loading() && !error();
  return { data, error, loading, loaded, refresh };
}
type Resource = {
  data(): unknown;
  loading(): boolean;
  error(): string;
  refresh(): Promise<void>;
};

/**
 * Skeleton bars while a resource loads, its error with a retry after a failure.
 * `keep` leaves loaded data on screen during a reload instead of the skeleton.
 */
export function LoadState(p: { of: Resource; keep?: boolean }) {
  const loading = () => p.of.loading() && !(p.keep && p.of.data() != null);
  return (
    <View class="gap-3" style={{ display: loading() || p.of.error() ? "flex" : "none" }}>
      {loading() ? (
        <View class="gap-2">
          <View class="h-3 w-40 rounded bg-secondary" />
          <View class="h-3 w-64 rounded bg-secondary" />
          <Note>{t("Loading…")}</Note>
        </View>
      ) : null}
      {p.of.error() ? (
        <View class="gap-3">
          <Note error>{p.of.error()}</Note>
          <Action label="Try again" onPress={() => void p.of.refresh()} />
        </View>
      ) : null}
    </View>
  );
}

/**
 * One user action at a time, with its busy, error and success state. After a write,
 * `refresh` reloads the screen and every `onWrite` listener is told. An action that
 * only reads or opens something passes `{ write: false }`. `text` is the success
 * message (see Msg), or a function of the action's result that gives one ("" shows none).
 */
export function operations(refresh?: () => Promise<unknown>) {
  let active = true;
  cleanup(() => {
    active = false;
  });
  const busy = signal(false),
    error = signal(""),
    success = signal("");
  async function run<T>(
    action: () => Promise<T>,
    text: Msg | ((result: T) => Msg) = "Saved.",
    options: { write?: boolean } = {},
  ) {
    if (!active || busy()) return false;
    busy.set(true);
    error.set("");
    success.set("");
    try {
      const result = await action();
      if (!active) return false;
      if (options.write !== false) {
        await refresh?.();
        // Listeners run after the caller has acted on the result (closed its sheet).
        setTimeout(() => {
          for (const listener of writes) listener();
        }, 0);
      }
      if (!active) return false;
      const shown = typeof text === "function" ? text(result) : text;
      success.set(tr(shown));
      return true;
    } catch (e) {
      if (active) error.set(message(e));
      return false;
    } finally {
      if (active) busy.set(false);
    }
  }
  return { busy, error, success, run, alive: () => active };
}
