import { cleanup, Image, openUrl, Picker, signal, Text, View } from "nsh";
import { Api, message, type Row } from "../api";
import { operations, remote } from "../data";
import { Action, Confirm, Feedback, Note } from "../ui";
import { t } from "../i18n";
import { truthy } from "../format";

/*
 * Printing and pictures. Labels go to the server's label printer webhook and
 * shopping lists to its thermal printer; pictures are Grocy files whose name
 * the entity stores (`picture_file_name`).
 */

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

/** Grocy file names travel base64-encoded in the path. */
export function fileKey(name: string): string {
  return btoa(String.fromCharCode(...new TextEncoder().encode(name)));
}
/** A stored name the server accepts, unique, whose encoded form has no path separator. */
export function storedName(original: string, type: string, fallback = "picture"): string {
  const base =
    original
      .replace(/\.[^.]*$/, "")
      .replace(/[^A-Za-z0-9_-]+/g, "-")
      .slice(0, 40) || fallback;
  const extension =
    /\.([A-Za-z0-9]{1,5})$/.exec(original)?.[1]?.toLowerCase() ??
    ({ "image/png": "png", "image/gif": "gif", "image/webp": "webp" } as Record<string, string>)[
      type
    ] ??
    (fallback === "picture" ? "jpg" : "bin");
  for (;;) {
    const name = `${Math.random().toString(36).slice(2, 10)}_${base}.${extension}`;
    if (!fileKey(name).includes("/")) return name;
  }
}

/**
 * An entity's picture: shown from the server, replaced from the photo
 * picker, or removed after a confirmation. The file and the entity's
 * `picture_file_name` change together.
 */
export function Picture(p: {
  api: Api;
  /** The file group: `productpictures`, `recipepictures`. */
  group: string;
  /** The entity whose `picture_file_name` names the file: `products`, `recipes`. */
  entity: string;
  id: number;
  name: string;
  file?: string | null;
  /** Stores the new file name on the entity; the default sets `picture_file_name` by id. */
  save?: (file: string | null) => Promise<unknown>;
  onChange?: (file: string | null) => void;
}) {
  let active = true;
  const op = operations();
  const link = (file: string | null) =>
    p.save ? p.save(file) : p.api.save(p.entity, { picture_file_name: file }, p.id);
  const file = signal(p.file ? String(p.file) : ""),
    url = signal(""),
    loadError = signal(""),
    removing = signal(false);
  let shown = "";
  function show(value: string) {
    if (shown) URL.revokeObjectURL(shown);
    shown = value;
    url.set(value);
  }
  cleanup(() => {
    active = false;
    if (shown) URL.revokeObjectURL(shown);
  });
  async function load() {
    loadError.set("");
    if (!file()) return show("");
    try {
      const response = await p.api.raw(
        `/api/files/${p.group}/${fileKey(file())}?force_serve_as=picture&best_fit_width=640&best_fit_height=640`,
      );
      const blob = await response.blob();
      if (active) show(URL.createObjectURL(blob));
    } catch (e) {
      if (active) {
        show("");
        loadError.set(message(e));
      }
    }
  }
  void load();
  /** The action gives the success message id; a cancelled pick gives none. */
  const run = (action: () => Promise<string>) => op.run(action, (text) => text);
  const choose = () =>
    run(async () => {
      const picked = await Picker.pickImages({ maxDimension: 1600, quality: 0.85 });
      const image = picked[0]?.file;
      if (!image) return "";
      const name = storedName(image.name || "picture.jpg", image.type);
      await p.api.raw(`/api/files/${p.group}/${fileKey(name)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/octet-stream" },
        body: image,
      });
      await link(name);
      const previous = file();
      if (previous)
        // The new picture is saved; a leftover old file is harmless.
        await p.api
          .raw(`/api/files/${p.group}/${fileKey(previous)}`, { method: "DELETE" })
          .catch(() => {});
      file.set(name);
      p.onChange?.(name);
      void load();
      return "Picture saved.";
    });
  const remove = () =>
    run(async () => {
      const previous = file();
      await link(null);
      file.set("");
      removing.set(false);
      p.onChange?.(null);
      show("");
      await p.api
        .raw(`/api/files/${p.group}/${fileKey(previous)}`, { method: "DELETE" })
        .catch(() => {});
      return "Picture removed.";
    });
  return (
    <View class="gap-3">
      {url() ? (
        <Image
          src={url()}
          accessibilityLabel={t("Picture of %s", p.name)}
          class="w-full h-48 rounded-xl border border-border bg-secondary"
        />
      ) : file() && !loadError() ? (
        <View class="w-full h-48 rounded-xl bg-secondary" />
      ) : null}
      {loadError() ? (
        <Note error>{t("The picture could not be loaded. %s", loadError())}</Note>
      ) : null}
      {removing() ? (
        <Confirm
          text={t("Remove the picture of %s? This cannot be undone.", p.name)}
          keep="Keep picture"
          confirm="Confirm removal"
          busy={op.busy()}
          onKeep={() => removing.set(false)}
          onConfirm={() => void remove()}
        />
      ) : (
        <View class="flex-row flex-wrap gap-2">
          <Action
            label={file() ? t("Replace picture") : t("Add picture")}
            icon={file() ? "pencil" : "plus"}
            disabled={op.busy()}
            onPress={() => void choose()}
          />
          {file() ? (
            <Action
              label="Remove picture"
              icon="trash"
              quiet
              disabled={op.busy()}
              onPress={() => removing.set(true)}
            />
          ) : null}
        </View>
      )}
      <Feedback error={op.error()} success={op.success()} />
    </View>
  );
}

/** Opens a URL outside the app, and says so when nothing on the device can. */
export async function openOutside(url: string): Promise<void> {
  const result = await openUrl(url);
  if (!result.opened) throw new Error(t("No app on this device can open the file."));
}

/** A quiet action that opens a server file in the system, with one line for its result. */
export function Download(p: {
  /** The address to open, already authorized (for example a calendar sharing link). */
  url: () => string | Promise<string>;
  label: string;
  done: string;
  quiet?: boolean;
}) {
  const op = operations();
  const run = () => op.run(async () => openOutside(await p.url()), p.done, { write: false });
  return (
    <View class="gap-2">
      <Action label={p.label} quiet={p.quiet} disabled={op.busy()} onPress={() => void run()} />
      <Feedback error={op.error()} success={op.success()} />
    </View>
  );
}

/** "Download Grocycode": the barcode image for a product, chore, battery or recipe. */
export function Grocycode(p: { api: Api; path: string }) {
  return (
    <Download
      url={() => p.api.downloadUrl(`${p.path}?download=true`)}
      label="Download Grocycode"
      done="Grocycode opened."
      quiet
    />
  );
}

/**
 * An equipment record's instruction manual: any file, kept as a Grocy file in
 * `equipmentmanuals` and named by `instruction_manual_file_name`.
 */
export function Manual(p: {
  api: Api;
  id: number;
  name: string;
  file?: string | null;
  onChange?: (file: string | null) => void;
}) {
  const op = operations();
  const file = signal(p.file ? String(p.file) : ""),
    removing = signal(false);
  const group = "equipmentmanuals";
  /** The action gives the success message id; a cancelled pick gives none. */
  const run = (action: () => Promise<string>, write = true) =>
    op.run(action, (text) => text, { write });
  const choose = () =>
    run(async () => {
      const picked = await Picker.pickFiles({ maxSize: 50 * 1024 * 1024 });
      const chosen = picked[0];
      if (!chosen) return "";
      if (!chosen.file) throw new Error(t("%s is too large to upload.", chosen.name));
      const name = storedName(chosen.name || "manual", chosen.type, "manual");
      await p.api.raw(`/api/files/${group}/${fileKey(name)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/octet-stream" },
        body: chosen.file,
      });
      await p.api.save("equipment", { instruction_manual_file_name: name }, p.id);
      const previous = file();
      if (previous)
        await p.api
          .raw(`/api/files/${group}/${fileKey(previous)}`, { method: "DELETE" })
          .catch(() => {});
      file.set(name);
      p.onChange?.(name);
      return "Manual saved.";
    });
  const remove = () =>
    run(async () => {
      const previous = file();
      await p.api.save("equipment", { instruction_manual_file_name: null }, p.id);
      file.set("");
      removing.set(false);
      p.onChange?.(null);
      await p.api
        .raw(`/api/files/${group}/${fileKey(previous)}`, { method: "DELETE" })
        .catch(() => {});
      return "Manual removed.";
    });
  const show = () =>
    run(async () => {
      await openOutside(await p.api.downloadUrl(`/api/files/${group}/${fileKey(file())}`));
      return "Manual opened.";
    }, false);
  return (
    <View class="gap-3">
      <Text class="text-[13px] font-medium text-muted-foreground">{t("Instruction manual")}</Text>
      {file() ? (
        <Note>{file().replace(/^[a-z0-9]+_/, "")}</Note>
      ) : (
        <Note>{t("No manual yet.")}</Note>
      )}
      {removing() ? (
        <Confirm
          text={t("Remove the manual of %s? This cannot be undone.", p.name)}
          keep="Keep manual"
          confirm="Confirm manual removal"
          busy={op.busy()}
          onKeep={() => removing.set(false)}
          onConfirm={() => void remove()}
        />
      ) : (
        <View class="flex-row flex-wrap gap-2">
          {file() ? (
            <Action label="Open manual" disabled={op.busy()} onPress={() => void show()} />
          ) : null}
          <Action
            label={file() ? t("Replace manual") : t("Add manual")}
            icon={file() ? "pencil" : "plus"}
            disabled={op.busy()}
            onPress={() => void choose()}
          />
          {file() ? (
            <Action
              label="Remove manual"
              icon="trash"
              quiet
              disabled={op.busy()}
              onPress={() => removing.set(true)}
            />
          ) : null}
        </View>
      )}
      <Feedback error={op.error()} success={op.success()} />
    </View>
  );
}
