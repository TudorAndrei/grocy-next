import { View } from "nsh";
import { Api, type Row } from "./api";
import { operations, remote } from "./data";
import { Action, Feedback } from "./ui";
import { t } from "./i18n";
import { truthy } from "./format";
import { message } from "./errors";

/* Labels go to the server's label printer webhook, shopping lists to its thermal printer. */

/** System configuration, loaded once per connection: it says which printers exist. */
const configs = new WeakMap<Api, Promise<Row>>();
function config(api: Api): Promise<Row> {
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
/** Which printers the server has: hidden until the configuration says so. */
export function printers(api: Api) {
  const state = remote(() => config(api));
  return {
    label: () => truthy(state.data()?.FEATURE_FLAG_LABEL_PRINTER),
    thermal: () => truthy(state.data()?.FEATURE_FLAG_THERMAL_PRINTER),
    /** Off: the server returns the label for a browser to send, which this client cannot do. */
    labelOnServer: () => truthy(state.data()?.LABEL_PRINTER_RUN_SERVER ?? true),
  };
}

/** A printer error a person can act on; the server's own text stays for anything else. */
function printerError(error: unknown, kind: "label" | "thermal"): string {
  const text = message(error);
  if (kind === "label" && /Label printer request failed/i.test(text))
    return t(
      "The label printer did not respond. Check the label printer webhook in the server settings.",
    );
  if (kind === "label" && /^(Client|Server) error/.test(text))
    return t("The label printer rejected the label. %s", text);
  if (kind === "thermal" && /Cannot initialise|Path must not be empty/i.test(text))
    return t(
      "The thermal printer is not set up or cannot be reached. Check the printer settings on the server.",
    );
  return text;
}

/** Sends print jobs and keeps their result; one job at a time. */
export function printing(api: Api) {
  const available = printers(api),
    job = operations();
  const send = (path: string, kind: "label" | "thermal") =>
    job.run(
      async () => {
        if (kind === "label" && !available.labelOnServer())
          throw new Error(
            t(
              "This server sends labels from the browser. Set LABEL_PRINTER_RUN_SERVER on the server to print from this app.",
            ),
          );
        try {
          await api.request(path);
        } catch (e) {
          throw new Error(printerError(e, kind), { cause: e });
        }
      },
      kind === "label" ? "Label sent to the printer." : "List sent to the printer.",
      { write: false },
    );
  return {
    ...available,
    busy: job.busy,
    error: job.error,
    success: job.success,
    printLabel: (path: string) => send(path, "label"),
    printList: (listId: string) =>
      send(
        `/api/print/shoppinglist/thermal?list=${encodeURIComponent(listId)}&printHeader=true`,
        "thermal",
      ),
  };
}

/** "Print label" for a product, stock entry, recipe, chore or battery (its `printlabel` route). */
export function PrintLabel(p: { api: Api; path: string; label?: string; quiet?: boolean }) {
  const job = printing(p.api);
  return (
    <View class="gap-2" style={{ display: job.label() ? "flex" : "none" }}>
      <Action
        label={p.label ?? t("Print label")}
        quiet={p.quiet}
        disabled={job.busy()}
        onPress={() => void job.printLabel(p.path)}
      />
      <Feedback error={job.error()} success={job.success()} />
    </View>
  );
}

/** Thermal printout of one shopping list. */
export function PrintList(p: { api: Api; listId: string }) {
  const job = printing(p.api);
  return (
    <View class="gap-2" style={{ display: job.thermal() && p.listId ? "flex" : "none" }}>
      <Action
        label="Print list"
        quiet
        disabled={job.busy()}
        onPress={() => void job.printList(p.listId)}
      />
      <Feedback error={job.error()} success={job.success()} />
    </View>
  );
}
