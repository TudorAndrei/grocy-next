import { cleanup, effect, Image, openUrl, Picker, signal, Text, View, type JSX } from "nsh";
import { Api } from "./api";
import { operations } from "./data";
import { Action, Confirm, Feedback, Note } from "./ui";
import { t, type Msg } from "./i18n";
import { message } from "./errors";

/*
 * Grocy files: pictures, manuals and the files of custom fields. A file lives in a
 * group (`productpictures`, `equipmentmanuals`, ...) under a stored name, and the
 * record that uses it keeps that name in one of its fields.
 */

/** Grocy file names travel base64-encoded in the path. */
export function fileKey(name: string): string {
  return btoa(String.fromCharCode(...new TextEncoder().encode(name)));
}
/** The address of a file by its encoded name (the form `fileKey` gives). */
export const keyPath = (group: string, key: string) => `/api/files/${group}/${key}`;
/** The address of a file by its stored name. */
export const filePath = (group: string, name: string) => keyPath(group, fileKey(name));

/** The text a `fileKey` encodes; the input itself when it is not base64. */
function unb64(text: string): string {
  try {
    return new TextDecoder().decode(Uint8Array.from(atob(text), (c) => c.charCodeAt(0)));
  } catch {
    return text;
  }
}
/**
 * A custom field's file or image value, `base64(stored name)_base64(shown name)`: the
 * stored file's encoded `key` and the `name` people see.
 */
export function fieldFile(value: string) {
  const [key = "", shownName = ""] = value.split("_");
  return { key, name: shownName ? unb64(shownName) : unb64(key) };
}
/** The value a custom field keeps for a file stored as `stored` and shown as `shown`. */
export const fieldFileValue = (stored: string, shown: string) =>
  `${fileKey(stored)}_${fileKey(shown)}`;

/**
 * A picture from the server, scaled to fit `size`, as a local address that follows
 * `path` ("" for none). Each address is released when it is replaced or unmounted.
 */
export function preview(api: Api, path: () => string, size: number) {
  const url = signal(""),
    error = signal("");
  let shown = "",
    wanted = "",
    alive = true;
  const show = (value: string) => {
    if (shown) URL.revokeObjectURL(shown);
    shown = value;
    url.set(value);
  };
  cleanup(() => {
    alive = false;
    if (shown) URL.revokeObjectURL(shown);
  });
  effect(() => {
    const next = path();
    if (next === wanted) return;
    wanted = next;
    error.set("");
    if (!next) return show("");
    void (async () => {
      try {
        const response = await api.raw(
          `${next}?force_serve_as=picture&best_fit_width=${size}&best_fit_height=${size}`,
        );
        const blob = await response.blob();
        if (alive && wanted === next) show(URL.createObjectURL(blob));
      } catch (e) {
        if (alive && wanted === next) {
          show("");
          error.set(message(e));
        }
      }
    })();
  });
  return { url, error };
}

/** A stored name the server accepts, unique, whose encoded form has no path separator. */
function storedName(original: string, type: string, fallback: string): string {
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

/** Photos are scaled down on the device before upload; other files may be up to 50 MB. */
const photoLimits = { maxDimension: 1600, quality: 0.85 };
const fileLimit = 50 * 1024 * 1024;
type Picked = { name: string; type: string; body: Blob };
/** One photo or file from the device; null when the person cancels. */
async function pickOne(photo: boolean): Promise<Picked | null> {
  if (photo) {
    const image = (await Picker.pickImages(photoLimits))[0]?.file;
    return image ? { name: image.name, type: image.type, body: image } : null;
  }
  const chosen = (await Picker.pickFiles({ maxSize: fileLimit }))[0];
  if (!chosen) return null;
  if (!chosen.file) throw new Error(t("%s is too large to upload.", chosen.name));
  return { name: chosen.name, type: chosen.type, body: chosen.file };
}
/**
 * Picks a photo or file from the device and stores it in `group`. Gives the `stored`
 * name and the `name` the person knows it by; null when the person cancels.
 */
export async function uploadPicked(
  api: Api,
  group: string,
  photo: boolean,
): Promise<{ stored: string; name: string } | null> {
  const picked = await pickOne(photo);
  if (!picked) return null;
  const fallback = photo ? "picture" : "file";
  const stored = storedName(picked.name || fallback, picked.type, fallback);
  await api.raw(filePath(group, stored), {
    method: "PUT",
    headers: { "Content-Type": "application/octet-stream" },
    body: picked.body,
  });
  return { stored, name: picked.name || stored };
}
/** Deletes a file no record names any more. A leftover file is harmless, so a failure is ignored. */
export async function deleteUnused(api: Api, path: string) {
  await api.raw(path, { method: "DELETE" }).catch(() => {});
}

/** Opens a URL outside the app, and says so when nothing on the device can. */
export async function openOutside(url: string): Promise<void> {
  const result = await openUrl(url);
  if (!result.opened) throw new Error(t("No app on this device can open the file."));
}

/**
 * The one file a record names (its picture, its manual): replaced from the device
 * or removed. The record's field and the stored file change together; the old file
 * goes once the record no longer names it.
 */
function fileSlot(p: {
  api: Api;
  group: string;
  photo: boolean;
  file?: string | null;
  /** Stores the new file name on the record. */
  link: (file: string | null) => Promise<unknown>;
  onChange?: (file: string | null) => void;
  saved: string;
  removed: string;
}) {
  const op = operations(),
    file = signal(p.file ? String(p.file) : ""),
    removing = signal(false);
  const set = (name: string) => {
    file.set(name);
    removing.set(false);
    p.onChange?.(name || null);
  };
  /** A cancelled pick saves nothing and shows no message. */
  const replace = () =>
    op.run(
      async () => {
        const uploaded = await uploadPicked(p.api, p.group, p.photo);
        if (!uploaded) return "";
        await p.link(uploaded.stored);
        const previous = file();
        set(uploaded.stored);
        if (previous) await deleteUnused(p.api, filePath(p.group, previous));
        return p.saved;
      },
      (text) => text,
    );
  const remove = () =>
    op.run(async () => {
      const previous = file();
      await p.link(null);
      set("");
      await deleteUnused(p.api, filePath(p.group, previous));
    }, p.removed);
  return { op, file, removing, replace, remove };
}

/**
 * A record's picture: shown from the server, replaced from the photo picker,
 * or removed after a confirmation.
 */
export function Picture(p: {
  api: Api;
  /** The file group: `productpictures`, `recipepictures`, `userpictures`. */
  group: string;
  /** The entity whose `picture_file_name` names the file. */
  entity: string;
  id: number;
  name: string;
  file?: string | null;
  /** Stores the new file name; the default sets `picture_file_name` by id. */
  save?: (file: string | null) => Promise<unknown>;
  onChange?: (file: string | null) => void;
}) {
  const slot = fileSlot({
    api: p.api,
    group: p.group,
    photo: true,
    file: p.file,
    link: (file) =>
      p.save ? p.save(file) : p.api.save(p.entity, { picture_file_name: file }, p.id),
    onChange: p.onChange,
    saved: "Picture saved.",
    removed: "Picture removed.",
  });
  const picture = preview(p.api, () => (slot.file() ? filePath(p.group, slot.file()) : ""), 640);
  return (
    <View class="gap-3">
      {picture.url() ? (
        <Image
          src={picture.url()}
          accessibilityLabel={t("Picture of %s", p.name)}
          class="w-full h-48 rounded-xl border border-border bg-secondary"
        />
      ) : slot.file() && !picture.error() ? (
        <View class="w-full h-48 rounded-xl bg-secondary" />
      ) : null}
      {picture.error() ? (
        <Note error>{t("The picture could not be loaded. %s", picture.error())}</Note>
      ) : null}
      <SlotActions
        slot={slot}
        labels={{
          add: "Add picture",
          replace: "Replace picture",
          remove: "Remove picture",
          ask: ["Remove the picture of %s? This cannot be undone.", p.name],
          keep: "Keep picture",
          confirm: "Confirm removal",
        }}
      />
    </View>
  );
}

/**
 * A file slot's add or replace and remove actions (after any `before` actions), the
 * removal question in their place while it is asked, and the outcome.
 */
function SlotActions(p: {
  slot: ReturnType<typeof fileSlot>;
  labels: { add: Msg; replace: Msg; remove: Msg; ask: Msg; keep: Msg; confirm: Msg };
  before?: JSX.Element;
}) {
  const slot = p.slot;
  return (
    <View class="gap-3">
      {slot.removing() ? (
        <Confirm
          text={p.labels.ask}
          keep={p.labels.keep}
          confirm={p.labels.confirm}
          busy={slot.op.busy()}
          onKeep={() => slot.removing.set(false)}
          onConfirm={() => void slot.remove()}
        />
      ) : (
        <View class="flex-row flex-wrap gap-2">
          {p.before}
          <Action
            label={slot.file() ? p.labels.replace : p.labels.add}
            icon={slot.file() ? "pencil" : "plus"}
            disabled={slot.op.busy()}
            onPress={() => void slot.replace()}
          />
          {slot.file() ? (
            <Action
              label={p.labels.remove}
              icon="trash"
              quiet
              disabled={slot.op.busy()}
              onPress={() => slot.removing.set(true)}
            />
          ) : null}
        </View>
      )}
      <Feedback error={slot.op.error()} success={slot.op.success()} />
    </View>
  );
}

/**
 * An equipment record's instruction manual: any file, kept in `equipmentmanuals`
 * and named by `instruction_manual_file_name`.
 */
export function Manual(p: {
  api: Api;
  id: number;
  name: string;
  file?: string | null;
  onChange?: (file: string | null) => void;
}) {
  const group = "equipmentmanuals";
  const slot = fileSlot({
    api: p.api,
    group,
    photo: false,
    file: p.file,
    link: (file) => p.api.save("equipment", { instruction_manual_file_name: file }, p.id),
    onChange: p.onChange,
    saved: "Manual saved.",
    removed: "Manual removed.",
  });
  const show = () =>
    slot.op.run(
      async () => openOutside(await p.api.downloadUrl(filePath(group, slot.file()))),
      "Manual opened.",
      { write: false },
    );
  return (
    <View class="gap-3">
      <Text class="text-[13px] font-medium text-muted-foreground">{t("Instruction manual")}</Text>
      {slot.file() ? (
        <Note>{slot.file().replace(/^[a-z0-9]+_/, "")}</Note>
      ) : (
        <Note>{t("No manual yet.")}</Note>
      )}
      <SlotActions
        slot={slot}
        labels={{
          add: "Add manual",
          replace: "Replace manual",
          remove: "Remove manual",
          ask: ["Remove the manual of %s? This cannot be undone.", p.name],
          keep: "Keep manual",
          confirm: "Confirm manual removal",
        }}
        before={
          slot.file() ? (
            <Action label="Open manual" disabled={slot.op.busy()} onPress={() => void show()} />
          ) : null
        }
      />
    </View>
  );
}

/** A quiet action that opens a server file in the system, with one line for its result. */
export function Download(p: {
  /** The address to open, already authorized (for example a calendar sharing link). */
  url: () => string | Promise<string>;
  label: Msg;
  done: Msg;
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
export function Grocycode(p: {
  api: Api;
  kind: "products" | "recipes" | "chores" | "batteries";
  id: unknown;
}) {
  return (
    <Download
      url={() => p.api.downloadUrl(`/api/v2/${p.kind}/${p.id}/grocycode?download=true`)}
      label="Download Grocycode"
      done="Grocycode opened."
      quiet
    />
  );
}
