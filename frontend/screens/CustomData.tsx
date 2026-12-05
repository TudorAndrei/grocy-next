import { cleanup, effect, Image, Picker, signal, Text, View } from "nsh";
import { Button } from "nsh/base";
import { Api, message, plain, type Row } from "../api";
import { remote, operations, Feedback, LoadState } from "../data";
import { fileKey, openOutside, storedName } from "./Media";
import {
  Action,
  Choice,
  DateField,
  Empty,
  Field,
  Icon,
  Note,
  Panel,
  Search,
  Subheading,
  Tabs,
  Toggle,
} from "../ui";
import { t, tn } from "../i18n";

/*
 * Custom data: the household's own record types (custom entities), the extra
 * fields any record type carries (custom fields), and the records of each
 * custom entity. Grocy stores a record's values as custom-field values of the
 * namespace `userentity-<name>`.
 */

const focusRing = "focus:outline-2 focus:outline-offset-2 focus:outline-ring";

/** Field types in the server's order, named the way the household reads them. */
const typeNames: Record<string, string> = {
  checkbox: "Checkbox",
  date: "Date",
  datetime: "Date and time",
  "number-integral": "Whole number",
  "number-decimal": "Decimal number",
  "number-currency": "Amount of money",
  file: "File",
  image: "Image",
  link: "Link",
  "link-with-title": "Link with title",
  "preset-checklist": "Checklist of options",
  "preset-list": "One of several options",
  "text-single-line": "Single-line text",
  "text-multi-line": "Multi-line text",
};
const typeName = (type: string) => t(typeNames[type] ?? type);
const presets = (type: string) => type === "preset-list" || type === "preset-checklist";
/** The options of a preset field: one per line of its configuration. */
const options = (config: unknown) =>
  String(config ?? "")
    .split("\n")
    .map((o) => o.trim())
    .filter(Boolean);
const humanize = (name: string) => {
  const words = name.replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
};
const truthy = (v: unknown) => v === true || v === 1 || v === "1";

type Catalog = {
  entities: string[];
  fieldTypes: string[];
  userentities: Row[];
  fields: Row[];
};

export function CustomData(p: { api: Api }) {
  const tab = signal("Records");
  const state = remote(async (s): Promise<Catalog> => {
    const [catalog, userentities, fields] = await Promise.all([
      p.api.request<Row>("/api/v2/custom-data/catalog", "GET", undefined, s),
      p.api.request<Row[]>("/api/objects/userentities", "GET", undefined, s),
      p.api.request<Row[]>("/api/v2/custom-data/fields", "GET", undefined, s),
    ]);
    return {
      entities: (catalog.entities ?? []) as string[],
      fieldTypes: (catalog.field_types ?? []) as string[],
      userentities,
      fields,
    };
  });
  /** A record type's name as the household knows it: a custom entity by its caption. */
  const entityName = (entity: string) => {
    if (entity.startsWith("userentity-")) {
      const name = entity.slice("userentity-".length);
      const found = state.data()?.userentities.find((e) => e.name === name);
      return found?.caption || name;
    }
    return humanize(entity);
  };
  // Tabs stay mounted while a save reloads the catalog, so their feedback survives.
  const ready = signal(false);
  effect(() => {
    if (state.data() && !ready()) ready.set(true);
  });
  const catalog = () => state.data()!;
  return (
    <View class="gap-5">
      <View class="gap-1">
        <Subheading title="Custom data" />
        <Note>
          {t(
            "Add your own record types, and extra fields to any record. Fields appear on the records they extend.",
          )}
        </Note>
      </View>
      <Tabs items={["Records", "Fields", "Entities"]} value={tab()} onChange={(v) => tab.set(v)} />
      <LoadState
        loading={state.loading() && !ready()}
        error={ready() ? "" : state.error()}
        retry={state.refresh}
      />
      {ready() && tab() === "Records" ? (
        <RecordsTab api={p.api} catalog={catalog} openEntities={() => tab.set("Entities")} />
      ) : null}
      {ready() && tab() === "Fields" ? (
        <FieldsTab api={p.api} catalog={catalog} entityName={entityName} refresh={state.refresh} />
      ) : null}
      {ready() && tab() === "Entities" ? (
        <EntitiesTab api={p.api} catalog={catalog} refresh={state.refresh} />
      ) : null}
    </View>
  );
}

/** A square icon button for quiet row actions; 44pt on phones. */
function RowAction(p: {
  icon: "pencil" | "trash";
  label: string;
  onPress: () => void;
  disabled?: boolean;
}) {
  return (
    <Button
      accessibilityLabel={t(p.label)}
      disabled={p.disabled}
      onPress={p.onPress}
      class={`w-11 h-11 md:w-8 md:h-8 rounded-md items-center justify-center hover:bg-accent active:bg-accent ${focusRing} disabled:opacity-40`}
    >
      <Icon name={p.icon} size={15} />
    </Button>
  );
}

/** One hairline row: a title, a muted line of detail, edit and delete. */
function ItemRow(p: {
  title: string;
  meta: string;
  busy: boolean;
  onEdit: () => void;
  onDelete: () => void;
  confirming: boolean;
  confirmText: string;
  keepLabel: string;
  onKeep: () => void;
  onConfirm: () => void;
}) {
  return (
    <View class="border-b border-border">
      <View class="flex-row items-center gap-3 min-h-[60px] md:min-h-[52px] py-2 md:pl-3">
        <View class="flex-1 min-w-0 gap-0.5 md:flex-row md:items-center md:gap-6">
          <Text
            style={{ numberOfLines: 1 }}
            class="text-[15px] md:text-sm font-medium text-foreground md:w-2/5 md:shrink-0"
          >
            {p.title}
          </Text>
          {p.meta ? (
            <Text
              style={{ numberOfLines: 1 }}
              class="text-[13px] text-muted-foreground tabular-nums md:flex-1 min-w-0"
            >
              {p.meta}
            </Text>
          ) : null}
        </View>
        <View class="flex-row items-center md:gap-0.5">
          <RowAction
            icon="pencil"
            label={t("Edit %s", p.title)}
            disabled={p.busy}
            onPress={p.onEdit}
          />
          <RowAction
            icon="trash"
            label={t("Delete %s", p.title)}
            disabled={p.busy}
            onPress={p.onDelete}
          />
        </View>
      </View>
      {p.confirming ? (
        <View class="mb-3 md:mx-3 rounded-lg bg-danger-soft px-3 py-2.5 gap-2 md:flex-row md:items-center md:justify-between">
          <View class="flex-row items-center gap-2 flex-1 min-w-0">
            <Icon name="alert" size={15} tint="destructive" />
            <Text role="alert" class="text-sm text-foreground flex-1">
              {p.confirmText}
            </Text>
          </View>
          <View class="flex-row gap-2 justify-end">
            <Action label={p.keepLabel} quiet onPress={p.onKeep} />
            <Action
              label="Confirm delete"
              danger
              icon="trash"
              disabled={p.busy}
              onPress={p.onConfirm}
            />
          </View>
        </View>
      ) : null}
    </View>
  );
}

/* ---------- Custom entities ---------- */

function EntitiesTab(p: { api: Api; catalog: () => Catalog; refresh: () => Promise<void> }) {
  const editing = signal(false),
    id = signal<number | undefined>(undefined),
    draft = signal<Row>({}),
    deleting = signal<number | null>(null);
  const op = operations(p.refresh);
  function edit(row?: Row) {
    deleting.set(null);
    id.set(row ? Number(row.id) : undefined);
    draft.set({
      name: String(row?.name ?? ""),
      caption: String(row?.caption ?? ""),
      description: String(row?.description ?? ""),
      show_in_sidebar_menu: row ? truthy(row.show_in_sidebar_menu) : true,
    });
    editing.set(true);
  }
  async function save() {
    const ok = await op.run(async () => {
      const d = draft();
      const name = String(d.name).trim(),
        caption = String(d.caption).trim();
      if (!name) throw new Error(t("Name is required."));
      if (!/^[A-Za-z0-9_]+$/.test(name))
        throw new Error(t("Use only letters, digits and underscores in the name."));
      if (!caption) throw new Error(t("Display name is required."));
      await p.api.save(
        "userentities",
        {
          name,
          caption,
          description: String(d.description).trim() || null,
          show_in_sidebar_menu: d.show_in_sidebar_menu ? 1 : 0,
        },
        id(),
      );
    }, "Entity saved.");
    if (ok) editing.set(false);
  }
  const count = (name: string) =>
    p.catalog().fields.filter((f) => f.entity === `userentity-${name}`).length;
  return (
    <View class="gap-4">
      <View class="flex-row items-center justify-between gap-3">
        <Subheading title="Entities" detail={String(p.catalog().userentities.length)} />
        <Action label="Add entity" icon="plus" primary onPress={() => edit()} />
      </View>
      <Feedback error={editing() ? "" : op.error()} success={op.success()} />
      <Panel
        open={editing()}
        title={id() == null ? t("New entity") : t("Edit entity")}
        onClose={() => editing.set(false)}
        busy={op.busy()}
        footer={
          <View class="gap-2">
            <Feedback error={op.error()} success="" />
            <Action label="Save entity" primary disabled={op.busy()} onPress={() => void save()} />
          </View>
        }
      >
        <Field
          label="Display name"
          value={draft().caption ?? ""}
          onChange={(v) => draft.set({ ...draft(), caption: v })}
        />
        <View class="gap-1.5">
          <Field
            label="Name"
            value={draft().name ?? ""}
            onChange={(v) => draft.set({ ...draft(), name: v })}
          />
          <Note>{t("Used by the API. Letters, digits and underscores only.")}</Note>
        </View>
        <Field
          label="Description"
          multiline
          value={draft().description ?? ""}
          onChange={(v) => draft.set({ ...draft(), description: v })}
        />
        <Toggle
          label="Show in the menu"
          checked={Boolean(draft().show_in_sidebar_menu)}
          onChange={(v) => draft.set({ ...draft(), show_in_sidebar_menu: v })}
        />
      </Panel>
      {!p.catalog().userentities.length ? (
        <Empty
          title="No custom entities yet"
          detail="An entity is a record type of your own, such as warranties or plants. Add one, then give it fields."
        />
      ) : null}
      <View class="border-t border-border">
        <Each of={p.catalog().userentities}>
          {(e) => (
            <ItemRow
              title={String(e().caption || e().name)}
              meta={[
                String(e().name),
                tn("%s field", "%s fields", count(e().name), count(e().name)),
                plain(e().description),
              ]
                .filter(Boolean)
                .join(" · ")}
              busy={op.busy()}
              onEdit={() => edit(e())}
              onDelete={() => deleting.set(Number(e().id))}
              confirming={deleting() === Number(e().id)}
              confirmText={t("Delete %s? This cannot be undone.", e().caption || e().name)}
              keepLabel="Keep entity"
              onKeep={() => deleting.set(null)}
              onConfirm={() =>
                void op.run(async () => {
                  await p.api.request(`/api/objects/userentities/${e().id}`, "DELETE");
                  deleting.set(null);
                }, "Entity deleted.")
              }
            />
          )}
        </Each>
      </View>
    </View>
  );
}

/* ---------- Custom fields ---------- */

function FieldsTab(p: {
  api: Api;
  catalog: () => Catalog;
  entityName: (entity: string) => string;
  refresh: () => Promise<void>;
}) {
  const filter = signal(""),
    query = signal(""),
    editing = signal(false),
    id = signal<number | undefined>(undefined),
    draft = signal<Row>({}),
    deleting = signal<number | null>(null);
  const op = operations(p.refresh);
  const entityItems = () =>
    p
      .catalog()
      .entities.map((e) => ({ value: e, title: p.entityName(e) }))
      .toSorted((a, b) => a.title.localeCompare(b.title));
  function edit(row?: Row) {
    deleting.set(null);
    id.set(row ? Number(row.id) : undefined);
    draft.set({
      entity: String(row?.entity ?? filter() ?? ""),
      name: String(row?.name ?? ""),
      caption: String(row?.caption ?? ""),
      type: String(row?.type ?? "text-single-line"),
      default_value: String(row?.default_value ?? ""),
      config: String(row?.config ?? ""),
      sort_number: row?.sort_number == null ? "" : String(row.sort_number),
      input_required: row ? truthy(row.input_required) : false,
      show_as_column_in_tables: row ? truthy(row.show_as_column_in_tables) : false,
    });
    editing.set(true);
  }
  async function save() {
    const ok = await op.run(async () => {
      const d = draft();
      const name = String(d.name).trim(),
        caption = String(d.caption).trim(),
        sort = String(d.sort_number).trim();
      if (!d.entity) throw new Error(t("Choose the record type this field extends."));
      if (!name) throw new Error(t("Name is required."));
      if (!/^[A-Za-z0-9_]+$/.test(name))
        throw new Error(t("Use only letters, digits and underscores in the name."));
      if (!caption) throw new Error(t("Display name is required."));
      if (sort && !Number.isInteger(Number(sort)))
        throw new Error(t("Sort order must be a whole number."));
      if (presets(d.type) && !options(d.config).length)
        throw new Error(t("Enter at least one option, one per line."));
      await p.api.save(
        "userfields",
        {
          entity: d.entity,
          name,
          caption,
          type: d.type,
          default_value: String(d.default_value).trim() || null,
          config: presets(d.type) ? options(d.config).join("\n") : null,
          sort_number: sort ? Number(sort) : 0,
          input_required: d.input_required ? 1 : 0,
          show_as_column_in_tables: d.show_as_column_in_tables ? 1 : 0,
        },
        id(),
      );
    }, "Field saved.");
    if (ok) editing.set(false);
  }
  const visible = () =>
    p
      .catalog()
      .fields.filter(
        (f) =>
          (!filter() || f.entity === filter()) &&
          [f.caption, f.name, typeName(f.type), p.entityName(f.entity)]
            .join(" ")
            .toLowerCase()
            .includes(query().trim().toLowerCase()),
      );
  /** Visible fields grouped by the record type they extend, groups by name. */
  const groups = () => {
    const by = new Map<string, Row[]>();
    for (const f of visible()) by.set(f.entity, [...(by.get(f.entity) ?? []), f]);
    return [...by.entries()]
      .map(([entity, fields]) => ({ entity, fields }))
      .toSorted((a, b) => p.entityName(a.entity).localeCompare(p.entityName(b.entity)));
  };
  return (
    <View class="gap-4">
      <View class="gap-3 md:flex-row md:items-center md:justify-between">
        <Subheading title="Fields" detail={String(p.catalog().fields.length)} />
        <View class="flex-row items-center gap-2">
          <Search label="Search fields" value={query()} onChange={(v) => query.set(v)} />
          <Action label="Add field" icon="plus" primary onPress={() => edit()} />
        </View>
      </View>
      <View class="md:w-72">
        <Choice
          label="Show fields for"
          value={filter()}
          items={[{ value: "", title: "All record types", fixed: true }, ...entityItems()]}
          onChange={(v) => filter.set(v)}
        />
      </View>
      <Feedback error={editing() ? "" : op.error()} success={op.success()} />
      <Panel
        open={editing()}
        title={id() == null ? t("New field") : t("Edit field")}
        onClose={() => editing.set(false)}
        busy={op.busy()}
        footer={
          <View class="gap-2">
            <Feedback error={op.error()} success="" />
            <Action label="Save field" primary disabled={op.busy()} onPress={() => void save()} />
          </View>
        }
      >
        <Choice
          label="Extends"
          value={draft().entity ?? ""}
          items={entityItems()}
          onChange={(v) => draft.set({ ...draft(), entity: v })}
        />
        <Field
          label="Display name"
          value={draft().caption ?? ""}
          onChange={(v) => draft.set({ ...draft(), caption: v })}
        />
        <View class="gap-1.5">
          <Field
            label="Name"
            value={draft().name ?? ""}
            onChange={(v) => draft.set({ ...draft(), name: v })}
          />
          <Note>{t("Used by the API. Letters, digits and underscores only.")}</Note>
        </View>
        <Choice
          label="Type"
          value={draft().type ?? ""}
          items={p.catalog().fieldTypes.map((kind) => ({ value: kind, title: typeName(kind) }))}
          onChange={(v) => draft.set({ ...draft(), type: v })}
        />
        {presets(draft().type) ? (
          <View class="gap-1.5">
            <Field
              label="Options"
              multiline
              value={draft().config ?? ""}
              onChange={(v) => draft.set({ ...draft(), config: v })}
            />
            <Note>{t("One option per line.")}</Note>
          </View>
        ) : null}
        <Field
          label="Default value"
          value={draft().default_value ?? ""}
          onChange={(v) => draft.set({ ...draft(), default_value: v })}
        />
        <Field
          label="Sort order"
          numeric
          value={draft().sort_number ?? ""}
          onChange={(v) => draft.set({ ...draft(), sort_number: v })}
        />
        <Toggle
          label="Required"
          checked={Boolean(draft().input_required)}
          onChange={(v) => draft.set({ ...draft(), input_required: v })}
        />
        <Toggle
          label="Show as a column in tables"
          checked={Boolean(draft().show_as_column_in_tables)}
          onChange={(v) => draft.set({ ...draft(), show_as_column_in_tables: v })}
        />
      </Panel>
      {!p.catalog().fields.length ? (
        <Empty
          title="No custom fields yet"
          detail="Add a field to keep extra details on products, chores, batteries or your own entities."
        />
      ) : !visible().length ? (
        <Empty title="No matches" detail="No field matches this search and record type.">
          <Action
            label="Show all fields"
            quiet
            onPress={() => {
              query.set("");
              filter.set("");
            }}
          />
        </Empty>
      ) : null}
      <Each of={groups()}>
        {(g) => (
          <View class="gap-1">
            <Text class="text-[13px] text-muted-foreground pt-2">{p.entityName(g().entity)}</Text>
            <View class="border-t border-border">
              <Each of={g().fields}>
                {(f) => (
                  <ItemRow
                    title={String(f().caption || f().name)}
                    meta={[
                      String(f().name),
                      typeName(String(f().type)),
                      truthy(f().input_required) ? t("Required") : "",
                      truthy(f().show_as_column_in_tables) ? t("Column") : "",
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                    busy={op.busy()}
                    onEdit={() => edit(f())}
                    onDelete={() => deleting.set(Number(f().id))}
                    confirming={deleting() === Number(f().id)}
                    confirmText={t(
                      "Delete %s? Its saved values are removed too. This cannot be undone.",
                      f().caption || f().name,
                    )}
                    keepLabel="Keep field"
                    onKeep={() => deleting.set(null)}
                    onConfirm={() =>
                      void op.run(async () => {
                        await p.api.request(`/api/objects/userfields/${f().id}`, "DELETE");
                        deleting.set(null);
                      }, "Field deleted.")
                    }
                  />
                )}
              </Each>
            </View>
          </View>
        )}
      </Each>
    </View>
  );
}

/* ---------- Custom records ---------- */

function RecordsTab(p: { api: Api; catalog: () => Catalog; openEntities: () => void }) {
  const entity = signal(String(p.catalog().userentities[0]?.name ?? ""));
  if (!p.catalog().userentities.length)
    return (
      <Empty
        title="No custom entities yet"
        detail="Records belong to a custom entity. Add an entity first, then add its records here."
      >
        <Action label="Add an entity" quiet onPress={p.openEntities} />
      </Empty>
    );
  return (
    <View class="gap-4">
      <View class="md:w-72">
        <Choice
          label="Entity"
          value={entity()}
          items={p.catalog().userentities.map((e) => ({
            value: String(e.name),
            title: String(e.caption || e.name),
          }))}
          onChange={(v) => entity.set(v)}
        />
      </View>
      <Each of={[entity()]}>{(name) => <Records api={p.api} name={name()} />}</Each>
    </View>
  );
}

function Records(p: { api: Api; name: string }) {
  const namespace = `userentity-${p.name}`;
  const state = remote((s) =>
    p.api.request<Row>(
      `/api/v2/custom-data/userobjects/${encodeURIComponent(p.name)}`,
      "GET",
      undefined,
      s,
    ),
  );
  const editing = signal(false),
    id = signal<number | undefined>(undefined),
    draft = signal<Record<string, string>>({}),
    deleting = signal<number | null>(null),
    query = signal("");
  const op = operations(state.refresh);
  const discard = (group: string, stored: string) => {
    unused.push({ group, stored });
  };
  const fields = () => (state.data()?.fields ?? []) as Row[];
  const rows = () => (state.data()?.rows ?? []) as Row[];
  const caption = () => String(state.data()?.userentity?.caption || p.name);
  const editable = () => fields();
  /** Files a saved record no longer uses; they are deleted once the save succeeds. */
  let unused: { group: string; stored: string }[] = [];
  function edit(row?: Row) {
    deleting.set(null);
    unused = [];
    id.set(row ? Number(row.id) : undefined);
    draft.set(
      Object.fromEntries(
        editable().map((f) => [
          String(f.name),
          row?.values?.[f.name] != null
            ? String(row.values[f.name])
            : row
              ? ""
              : String(f.default_value ?? ""),
        ]),
      ),
    );
    editing.set(true);
  }
  const set = (name: string, value: string) => draft.set({ ...draft(), [name]: value });
  async function save() {
    const ok = await op.run(async () => {
      const body: Row = {};
      for (const f of editable()) {
        const value = String(draft()[f.name] ?? "").trim();
        const label = String(f.caption || f.name);
        if (truthy(f.input_required) && (!value || (f.type === "checkbox" && value !== "1")))
          throw new Error(t("%s is required.", label));
        if (value && String(f.type).startsWith("number-") && !Number.isFinite(Number(value)))
          throw new Error(t("%s must be a number.", label));
        if (value && f.type === "number-integral" && !Number.isInteger(Number(value)))
          throw new Error(t("%s must be a whole number.", label));
        body[f.name] = value;
      }
      if (id() == null) {
        const created = await p.api.request<Row>("/api/objects/userobjects", "POST", {
          userentity_id: Number(state.data()?.userentity?.id),
        });
        // Keep the new record's id so a failed value save retries on the same record.
        id.set(Number(created.created_object_id));
      }
      if (Object.keys(body).length)
        await p.api.request(`/api/userfields/${namespace}/${id()}`, "PUT", body);
      // The record no longer points at replaced or removed files; a leftover file is harmless.
      const old = unused;
      unused = [];
      for (const u of old)
        await p.api.raw(`/api/files/${u.group}/${u.stored}`, { method: "DELETE" }).catch(() => {});
    }, "Record saved.");
    if (ok) editing.set(false);
  }
  const title = (r: Row) => {
    const first = fields()[0];
    return (first && shown(first, r.values?.[first.name])) || `${caption()} ${r.id}`;
  };
  const meta = (r: Row) =>
    fields()
      .slice(1)
      .map((f) => {
        const v = shown(f, r.values?.[f.name]);
        return v ? `${f.caption || f.name}: ${v}` : "";
      })
      .filter(Boolean)
      .join(" · ");
  const visible = () =>
    rows().filter((r) =>
      [title(r), meta(r)].join(" ").toLowerCase().includes(query().trim().toLowerCase()),
    );
  const loaded = () => !state.loading() && !state.error();
  return (
    <View class="gap-4">
      <View class="gap-3 md:flex-row md:items-center md:justify-between">
        <Subheading title={caption()} detail={loaded() ? String(rows().length) : undefined} />
        <View class="flex-row items-center gap-2">
          <Search label="Search records" value={query()} onChange={(v) => query.set(v)} />
          <Action
            label="Add record"
            icon="plus"
            primary
            disabled={!loaded()}
            onPress={() => edit()}
          />
        </View>
      </View>
      <Feedback error={editing() ? "" : op.error()} success={op.success()} />
      <Panel
        open={editing()}
        title={id() == null ? t("New %s record", caption()) : t("Edit %s record", caption())}
        onClose={() => editing.set(false)}
        busy={op.busy()}
        footer={
          <View class="gap-2">
            <Feedback error={op.error()} success="" />
            <Action label="Save record" primary disabled={op.busy()} onPress={() => void save()} />
          </View>
        }
      >
        {!fields().length ? (
          <Note>
            {t("This entity has no fields yet. Add fields to it under Fields to record details.")}
          </Note>
        ) : null}
        <Each of={editable()}>
          {(f) => (
            <ValueField
              api={p.api}
              field={f()}
              value={draft()[f().name] ?? ""}
              onChange={(v) => set(f().name, v)}
              discard={discard}
            />
          )}
        </Each>
      </Panel>
      <LoadState loading={state.loading()} error={state.error()} retry={state.refresh} />
      {loaded() && !rows().length ? (
        <Empty
          title={t("No %s records yet", caption())}
          detail="Add the first record and it will be listed here."
        />
      ) : loaded() && !visible().length ? (
        <Empty title="No matches" detail={t("No record matches “%s”.", query().trim())}>
          <Action label="Clear search" quiet onPress={() => query.set("")} />
        </Empty>
      ) : null}
      <View class="border-t border-border">
        <Each of={loaded() ? visible() : []}>
          {(r) => (
            <ItemRow
              title={title(r())}
              meta={meta(r())}
              busy={op.busy()}
              onEdit={() => edit(r())}
              onDelete={() => deleting.set(Number(r().id))}
              confirming={deleting() === Number(r().id)}
              confirmText={t("Delete %s? This cannot be undone.", title(r()))}
              keepLabel="Keep record"
              onKeep={() => deleting.set(null)}
              onConfirm={() =>
                void op.run(async () => {
                  await p.api.request(`/api/objects/userobjects/${r().id}`, "DELETE");
                  deleting.set(null);
                }, "Record deleted.")
              }
            />
          )}
        </Each>
      </View>
    </View>
  );
}

/** A saved value as a short line: checkboxes as yes/no, links by their title. */
function shown(f: Row, value: unknown): string {
  if (value == null || value === "") return "";
  if (f.type === "checkbox") return truthy(value) ? t("Yes") : t("No");
  if (f.type === "link-with-title") {
    try {
      const data = JSON.parse(String(value));
      return String(data?.title || data?.link || "");
    } catch {
      return String(value);
    }
  }
  if (f.type === "preset-checklist") return String(value).split(",").join(", ");
  if (f.type === "file" || f.type === "image") return fileTitle(String(value));
  return plain(value);
}

/** The control that fits a custom field's type. Values travel as Grocy's strings. */
function ValueField(p: {
  api: Api;
  field: Row;
  value: string;
  onChange: (v: string) => void;
  discard: (group: string, stored: string) => void;
}) {
  const label = `${p.field.caption || p.field.name}${truthy(p.field.input_required) ? "" : t(" (optional)")}`;
  const type = String(p.field.type);
  if (type === "checkbox")
    return (
      <Toggle
        label={String(p.field.caption || p.field.name)}
        checked={p.value === "1"}
        onChange={(v) => p.onChange(v ? "1" : "0")}
      />
    );
  if (type === "date")
    return <DateField label={label} value={p.value} optional onChange={p.onChange} />;
  if (type === "file" || type === "image")
    return (
      <FileValue
        api={p.api}
        label={label}
        image={type === "image"}
        value={p.value}
        onChange={p.onChange}
        discard={p.discard}
      />
    );
  if (type === "preset-list")
    return (
      <Choice
        label={label}
        value={p.value}
        items={[
          { value: "", title: "None", fixed: true },
          ...options(p.field.config).map((o) => ({ value: o, title: o })),
        ]}
        onChange={p.onChange}
      />
    );
  if (type === "preset-checklist") {
    const chosen = () => p.value.split(",").filter(Boolean);
    const all = options(p.field.config);
    return (
      <View class="gap-1">
        <Text class="text-[13px] font-medium text-muted-foreground">{label}</Text>
        <Each of={all}>
          {(o) => (
            <Toggle
              label={o()}
              checked={chosen().includes(o())}
              onChange={(v) =>
                p.onChange(all.filter((x) => (x === o() ? v : chosen().includes(x))).join(","))
              }
            />
          )}
        </Each>
      </View>
    );
  }
  if (type === "link-with-title") {
    const data = (): Row => {
      try {
        const parsed = p.value ? JSON.parse(p.value) : {};
        return parsed && typeof parsed === "object" ? parsed : { link: p.value };
      } catch {
        return { link: p.value };
      }
    };
    const update = (patch: Row) => {
      const next = { link: data().link ?? "", title: data().title ?? "", ...patch };
      p.onChange(next.link || next.title ? JSON.stringify(next) : "");
    };
    return (
      <View class="gap-3">
        <Field
          label={t("%s: title", label)}
          value={String(data().title ?? "")}
          onChange={(v) => update({ title: v })}
        />
        <Field
          label={t("%s: address", label)}
          value={String(data().link ?? "")}
          placeholder="https://"
          onChange={(v) => update({ link: v })}
        />
      </View>
    );
  }
  return (
    <Field
      label={label}
      value={p.value}
      numeric={type.startsWith("number-")}
      multiline={type === "text-multi-line"}
      placeholder={
        type === "datetime" ? t("YYYY-MM-DD HH:MM:SS") : type === "link" ? "https://" : undefined
      }
      onChange={p.onChange}
    />
  );
}

/*
 * File and image values. Grocy stores `base64(stored name)_base64(shown name)`:
 * the file lives in `userfiles` (files) or `userpictures` (images) under the
 * stored name, and the second part is the name people see.
 */
const b64 = (text: string) => fileKey(text);
const unb64 = (text: string): string => {
  try {
    return new TextDecoder().decode(Uint8Array.from(atob(text), (c) => c.charCodeAt(0)));
  } catch {
    return text;
  }
};
const fileParts = (value: string) => {
  const [stored = "", shownName = ""] = value.split("_");
  return { stored, name: shownName ? unb64(shownName) : unb64(stored) };
};
const fileTitle = (value: string) => fileParts(value).name;

function FileValue(p: {
  api: Api;
  label: string;
  image: boolean;
  value: string;
  onChange: (v: string) => void;
  discard: (group: string, stored: string) => void;
}) {
  let active = true;
  let shownUrl = "";
  const group = p.image ? "userpictures" : "userfiles";
  const busy = signal(false),
    error = signal(""),
    url = signal("");
  const show = (value: string) => {
    if (shownUrl) URL.revokeObjectURL(shownUrl);
    shownUrl = value;
    url.set(value);
  };
  cleanup(() => {
    active = false;
    if (shownUrl) URL.revokeObjectURL(shownUrl);
  });
  let loaded = "";
  effect(() => {
    const value = p.value;
    if (!p.image || value === loaded) return;
    loaded = value;
    if (!value) return show("");
    void (async () => {
      try {
        const response = await p.api.raw(
          `/api/files/${group}/${fileParts(value).stored}?force_serve_as=picture&best_fit_width=320&best_fit_height=320`,
        );
        const blob = await response.blob();
        if (active && loaded === value) show(URL.createObjectURL(blob));
      } catch (e) {
        if (active) error.set(t("The image could not be loaded. %s", message(e)));
      }
    })();
  });
  async function choose() {
    if (busy()) return;
    busy.set(true);
    error.set("");
    try {
      let original: string, body: Blob, type: string;
      if (p.image) {
        const image = (await Picker.pickImages({ maxDimension: 1600, quality: 0.85 }))[0];
        if (!image?.file) return;
        ({ name: original, type } = image.file);
        body = image.file;
      } else {
        const chosen = (await Picker.pickFiles({ maxSize: 50 * 1024 * 1024 }))[0];
        if (!chosen) return;
        if (!chosen.file) throw new Error(t("%s is too large to upload.", chosen.name));
        original = chosen.name;
        type = chosen.type;
        body = chosen.file;
      }
      const stored = storedName(original || "file", type, p.image ? "picture" : "file");
      await p.api.raw(`/api/files/${group}/${b64(stored)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/octet-stream" },
        body,
      });
      const previous = p.value;
      if (previous) p.discard(group, fileParts(previous).stored);
      p.onChange(`${b64(stored)}_${b64(original || stored)}`);
    } catch (e) {
      if (active) error.set(message(e));
    } finally {
      if (active) busy.set(false);
    }
  }
  async function open() {
    try {
      await openOutside(
        await p.api.downloadUrl(`/api/files/${group}/${fileParts(p.value).stored}`),
      );
    } catch (e) {
      error.set(message(e));
    }
  }
  const noun = p.image ? "image" : "file";
  return (
    <View class="gap-2">
      <Text class="text-[13px] font-medium text-muted-foreground">{p.label}</Text>
      {p.image && url() ? (
        <Image
          src={url()}
          accessibilityLabel={t("%s image", p.label)}
          class="w-full h-40 rounded-xl border border-border bg-secondary"
        />
      ) : null}
      <Note>{p.value ? fileTitle(p.value) : t("No %s yet.", noun)}</Note>
      <View class="flex-row flex-wrap gap-2">
        {p.value && !p.image ? (
          <Action
            label={t("Open %s", p.label)}
            quiet
            disabled={busy()}
            onPress={() => void open()}
          />
        ) : null}
        <Action
          label={p.value ? t("Replace %s: %s", noun, p.label) : t("Add %s: %s", noun, p.label)}
          icon={p.value ? "pencil" : "plus"}
          disabled={busy()}
          onPress={() => void choose()}
        />
        {p.value ? (
          <Action
            label={t("Remove %s: %s", noun, p.label)}
            icon="trash"
            quiet
            disabled={busy()}
            onPress={() => {
              p.discard(group, fileParts(p.value).stored);
              p.onChange("");
            }}
          />
        ) : null}
      </View>
      {error() ? <Note error>{error()}</Note> : null}
    </View>
  );
}
