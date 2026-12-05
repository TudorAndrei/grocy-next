import { signal, Text, View, windowSize } from "nsh";
import { Button } from "nsh/base";
import { Api, plain, type Row } from "../api";
import { remote, operations, Feedback, LoadState } from "../data";
import { Manual } from "./Media";
import { RichText, hasMarkup } from "../rich";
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
  Toggle,
} from "../ui";
import { t } from "../i18n";

type Option = { value: string; title: string };
type FieldKind =
  | "text"
  | "multiline"
  | "number"
  | "relation"
  | "toggle"
  | "choice"
  | "date"
  | "weekdays"
  | "assignees"
  | "readonly";
type FieldDef = {
  key: string;
  label: string;
  kind: FieldKind;
  relation?: string;
  choices?: Option[];
  required?: boolean;
  initial?: string;
  /** Heading shown above this field and the ones after it. */
  section?: string;
  /** The field shows only while this holds for the draft; hidden fields are cleared on save. */
  when?: (draft: Row) => boolean;
};
type Definition = {
  title: string;
  /** Singular, lower case: "Add location", "New location". */
  one: string;
  fields: FieldDef[];
};
const text = (key: string, label: string, required = false, initial?: string): FieldDef => ({
  key,
  label,
  kind: "text",
  required,
  initial,
});
const note = (key: string, label: string): FieldDef => ({ key, label, kind: "multiline" });
const number = (key: string, label: string, initial?: string): FieldDef => ({
  key,
  label,
  kind: "number",
  initial,
});
const relation = (key: string, label: string, entity: string, required = false): FieldDef => ({
  key,
  label,
  kind: "relation",
  relation: entity,
  required,
});
/** A yes/no column stored as 0 or 1. */
const toggle = (key: string, label: string, initial = "0"): FieldDef => ({
  key,
  label,
  kind: "toggle",
  initial,
});
const choice = (key: string, label: string, choices: Option[], initial: string): FieldDef => ({
  key,
  label,
  kind: "choice",
  choices,
  initial,
  required: true,
});
const date = (key: string, label: string): FieldDef => ({ key, label, kind: "date" });
const readonly = (key: string, label: string): FieldDef => ({ key, label, kind: "readonly" });
/** Weekdays stored as Grocy does: lower-case names joined by commas. */
const weekdays = (key: string, label: string): FieldDef => ({
  key,
  label,
  kind: "weekdays",
  when: (d) => d.period_type === "weekly",
});
/** User ids stored comma separated; shown while someone is assigned automatically. */
const assignees = (key: string, label: string): FieldDef => ({
  key,
  label,
  kind: "assignees",
  relation: "users",
  when: (d) => Boolean(d.assignment_type) && d.assignment_type !== "no-assignment",
});
/** Mark the first field of a section. */
const section = (title: string, field: FieldDef): FieldDef => ({ ...field, section: title });

const periodTypes: Option[] = [
  { value: "manually", title: "When needed" },
  { value: "adaptive", title: "Adaptive, from past executions" },
  { value: "hourly", title: "Hourly" },
  { value: "daily", title: "Daily" },
  { value: "weekly", title: "Weekly" },
  { value: "monthly", title: "Monthly" },
  { value: "yearly", title: "Yearly" },
];
const assignmentTypes: Option[] = [
  { value: "no-assignment", title: "No assignment" },
  { value: "who-least-did-first", title: "Who did it least first" },
  { value: "random", title: "Random" },
  { value: "in-alphabetical-order", title: "In alphabetical order" },
];
const dueTypes: Option[] = [
  { value: "1", title: "Best before date" },
  { value: "2", title: "Expiration date" },
];
const labelTypes: Option[] = [
  { value: "0", title: "No label" },
  { value: "1", title: "Single label" },
  { value: "2", title: "Label per unit" },
];
const recipeTypes: Option[] = [
  { value: "normal", title: "Recipe" },
  { value: "mealplan-day", title: "Meal plan day" },
  { value: "mealplan-week", title: "Meal plan week" },
];
const definitions: Record<string, Definition> = {
  products: {
    title: "Products",
    one: "product",
    fields: [
      section("Basics", text("name", "Product name", true)),
      note("description", "Description"),
      relation("parent_product_id", "Parent product", "products"),
      relation("product_group_id", "Product group", "product_groups"),
      relation("location_id", "Default location", "locations", true),
      relation("default_consume_location_id", "Default consume location", "locations"),
      relation("shopping_location_id", "Default store", "shopping_locations"),
      toggle("active", "Active", "1"),
      section("Units", relation("qu_id_stock", "Stock unit", "quantity_units", true)),
      relation("qu_id_purchase", "Purchase unit", "quantity_units", true),
      relation("qu_id_consume", "Consume unit", "quantity_units"),
      relation("qu_id_price", "Price unit", "quantity_units"),
      number("quick_consume_amount", "Quick consume amount", "1"),
      number("quick_open_amount", "Quick open amount", "1"),
      section("Stock levels", number("min_stock_amount", "Minimum stock", "0")),
      toggle("cumulate_min_stock_amount_of_sub_products", "Count sub products towards minimum"),
      toggle("enable_tare_weight_handling", "Weigh with a tare weight"),
      number("tare_weight", "Tare weight", "0"),
      number("calories", "Calories per stock unit"),
      section("Due dates", choice("due_type", "Due date type", dueTypes, "1")),
      number("default_best_before_days", "Default due days", "0"),
      number("default_best_before_days_after_open", "Due days after opening", "0"),
      number("default_best_before_days_after_freezing", "Due days after freezing", "0"),
      number("default_best_before_days_after_thawing", "Due days after thawing", "0"),
      section("Stock behaviour", toggle("should_not_be_frozen", "Should not be frozen")),
      toggle("treat_opened_as_out_of_stock", "Treat opened as out of stock", "1"),
      toggle("move_on_open", "Move to the consume location on open"),
      toggle("disable_open", "Disable opening"),
      toggle("no_own_stock", "Has no own stock"),
      toggle("hide_on_stock_overview", "Hide on stock overview"),
      toggle("not_check_stock_fulfillment_for_recipes", "Ignore stock for recipe fulfilment"),
      section("Labels", choice("default_stock_label_type", "Stock label", labelTypes, "0")),
      toggle("auto_reprint_stock_label", "Reprint label automatically"),
    ],
  },
  locations: {
    title: "Locations",
    one: "location",
    fields: [
      text("name", "Location name", true),
      note("description", "Description"),
      toggle("is_freezer", "Freezer"),
      toggle("active", "Active", "1"),
    ],
  },
  quantity_units: {
    title: "Quantity units",
    one: "quantity unit",
    fields: [text("name", "Singular name", true), text("name_plural", "Plural name", true)],
  },
  quantity_unit_conversions: {
    title: "Unit conversions",
    one: "unit conversion",
    fields: [
      relation("from_qu_id", "From unit", "quantity_units", true),
      relation("to_qu_id", "To unit", "quantity_units", true),
      number("factor", "Conversion factor", "1"),
      relation("product_id", "Product (optional)", "products"),
    ],
  },
  product_groups: {
    title: "Product groups",
    one: "product group",
    fields: [text("name", "Group name", true), note("description", "Description")],
  },
  shopping_locations: {
    title: "Stores",
    one: "store",
    fields: [text("name", "Store name", true), note("description", "Description")],
  },
  product_barcodes: {
    title: "Barcodes",
    one: "barcode",
    fields: [
      relation("product_id", "Product", "products", true),
      text("barcode", "Barcode", true),
      relation("qu_id", "Unit", "quantity_units"),
      number("amount", "Quantity", "1"),
    ],
  },
  recipes: {
    title: "Recipes",
    one: "recipe",
    fields: [
      text("name", "Recipe name", true),
      choice("type", "Type", recipeTypes, "normal"),
      note("description", "Preparation"),
      number("base_servings", "Base servings", "1"),
      number("desired_servings", "Desired servings", "1"),
      relation("product_id", "Produced product", "products"),
    ],
  },
  recipes_pos: {
    title: "Recipe ingredients",
    one: "recipe ingredient",
    fields: [
      relation("recipe_id", "Recipe", "recipes", true),
      relation("product_id", "Product", "products", true),
      number("amount", "Quantity", "1"),
      relation("qu_id", "Unit", "quantity_units"),
      text("ingredient_group", "Ingredient group"),
      text("note", "Note"),
    ],
  },
  recipes_nestings: {
    title: "Included recipes",
    one: "included recipe",
    fields: [
      relation("recipe_id", "Recipe", "recipes", true),
      relation("includes_recipe_id", "Included recipe", "recipes", true),
      number("servings", "Servings", "1"),
    ],
  },
  shopping_lists: {
    title: "Shopping lists",
    one: "shopping list",
    fields: [text("name", "List name", true), note("description", "Notes")],
  },
  meal_plan_sections: {
    title: "Meal plan sections",
    one: "meal plan section",
    fields: [
      text("name", "Section name", true),
      number("sort_number", "Sort number", "0"),
      text("time_info", "Time info"),
    ],
  },
  tasks: {
    title: "Tasks",
    one: "task",
    fields: [
      text("name", "Task name", true),
      note("description", "Description"),
      date("due_date", "Due date"),
      relation("category_id", "Category", "task_categories"),
      relation("assigned_to_user_id", "Assigned to", "users"),
      readonly("done", "Status"),
    ],
  },
  task_categories: {
    title: "Task categories",
    one: "task category",
    fields: [text("name", "Category name", true), note("description", "Description")],
  },
  chores: {
    title: "Chores",
    one: "chore",
    fields: [
      section("Basics", text("name", "Chore name", true)),
      note("description", "Description"),
      toggle("active", "Active", "1"),
      section("Schedule", choice("period_type", "Repeats", periodTypes, "manually")),
      number("period_interval", "Period interval", "1"),
      number("period_days", "Period days"),
      weekdays("period_config", "Weekdays"),
      date("start_date", "Start date"),
      toggle("track_date_only", "Track the date only"),
      toggle("rollover", "Roll over when overdue"),
      section(
        "Assignment",
        choice("assignment_type", "Assignment", assignmentTypes, "no-assignment"),
      ),
      assignees("assignment_config", "Assigned users"),
      section(
        "Consumption",
        toggle("consume_product_on_execution", "Consume a product on execution"),
      ),
      relation("product_id", "Product", "products"),
      number("product_amount", "Product amount"),
    ],
  },
  batteries: {
    title: "Batteries",
    one: "battery",
    fields: [
      text("name", "Battery name", true),
      note("description", "Description"),
      text("used_in", "Used in"),
      number("charge_interval_days", "Charge interval (days)", "0"),
      toggle("active", "Active", "1"),
    ],
  },
  equipment: {
    title: "Equipment",
    one: "equipment",
    fields: [text("name", "Equipment name", true), note("description", "Description")],
  },
};
/** Record types grouped the way the household thinks about them. */
const groups: { title: string; entities: string[] }[] = [
  {
    title: "Stock",
    entities: [
      "products",
      "locations",
      "quantity_units",
      "quantity_unit_conversions",
      "product_groups",
      "product_barcodes",
      "shopping_locations",
    ],
  },
  {
    title: "Meals",
    entities: [
      "recipes",
      "recipes_pos",
      "recipes_nestings",
      "shopping_lists",
      "meal_plan_sections",
    ],
  },
  {
    title: "Household",
    entities: ["tasks", "task_categories", "chores", "batteries", "equipment"],
  },
];
const weekdayNames = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
/** Some record types list their related rows from a dedicated route. */
const optionsPath = (table: string) => (table === "users" ? "/api/users" : `/api/objects/${table}`);
const focusRing = "focus:outline-2 focus:outline-offset-2 focus:outline-ring";

const wide = () => windowSize().width >= 768;
export function Catalog(p: { api: Api }) {
  const entity = signal("products"),
    picking = signal(false);
  return (
    <View class="gap-5 md:flex-row md:items-start md:gap-10">
      {wide() ? (
        /* Desktop: the grouped record types sit beside the records. */
        <View class="w-48 shrink-0">
          <TypeList value={entity()} onChange={(v) => entity.set(v)} />
        </View>
      ) : (
        /* Phone: one row names the current type and opens the same list. */
        <View class="gap-2">
          <Button
            accessibilityLabel="Record type"
            selected={picking()}
            onPress={() => picking.set(!picking())}
            class={`min-h-12 px-3 flex-row items-center gap-3 rounded-lg border border-input bg-card active:bg-accent ${focusRing}`}
          >
            <Text class="text-[13px] text-muted-foreground">{t("Record type")}</Text>
            <Text class="flex-1 text-[15px] font-medium text-foreground">
              {definitions[entity()].title}
            </Text>
            <Icon name={picking() ? "chevron-down" : "chevron-right"} size={15} />
          </Button>
          {picking() ? (
            <View class="rounded-lg border border-border bg-card py-2">
              <TypeList
                value={entity()}
                checked
                onChange={(v) => {
                  entity.set(v);
                  picking.set(false);
                }}
              />
            </View>
          ) : null}
        </View>
      )}
      <View class="flex-1 min-w-0">
        <Each of={[entity()]}>{(e) => <Records api={p.api} entity={e()} />}</Each>
      </View>
    </View>
  );
}

function TypeList(p: {
  value: string;
  onChange: (entity: string) => void;
  /** Mark the chosen type with a check (the phone list). */
  checked?: boolean;
}) {
  return (
    <View class="gap-4 md:gap-5">
      <Each of={groups}>
        {(g) => (
          <View class="gap-0.5 px-1 md:px-0">
            <Text class="px-2.5 pb-1 text-[13px] text-muted-foreground">{g().title}</Text>
            <Each of={g().entities}>
              {(e) => (
                <Button
                  selected={p.value === e()}
                  onPress={() => p.onChange(e())}
                  class={`min-h-11 md:min-h-8 px-2.5 flex-row items-center justify-between rounded-md ${p.value === e() ? "bg-selected" : "bg-transparent hover:bg-accent"} ${focusRing}`}
                >
                  <Text
                    class={`text-[15px] md:text-sm ${p.value === e() ? "font-medium text-foreground" : "text-ink-soft"}`}
                  >
                    {definitions[e()].title}
                  </Text>
                  {p.checked && p.value === e() ? (
                    <Icon name="check" size={15} tint="foreground" />
                  ) : null}
                </Button>
              )}
            </Each>
          </View>
        )}
      </Each>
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

/** The control for one field, chosen by its kind. Values are strings until saved. */
function FieldControl(p: {
  field: FieldDef;
  value: string;
  options: Row[];
  /** A record that must not be offered, such as the product itself as its parent. */
  exclude?: number;
  onChange: (value: string) => void;
}) {
  const f = p.field;
  if (f.kind === "toggle")
    return (
      <Toggle
        label={f.label}
        checked={p.value === "1"}
        onChange={(v) => p.onChange(v ? "1" : "0")}
      />
    );
  if (f.kind === "date")
    return <DateField label={f.label} value={p.value} optional onChange={p.onChange} />;
  if (f.kind === "choice")
    return (
      <Choice label={f.label} value={p.value} items={f.choices ?? []} fixed onChange={p.onChange} />
    );
  if (f.kind === "relation") {
    const items = p.options
      .filter((r) => p.exclude == null || Number(r.id) !== p.exclude)
      .map((r) => ({
        value: String(r.id),
        title: String(r.name || r.display_name || r.username || r.id),
      }));
    return (
      <Choice
        label={f.label}
        value={p.value}
        onChange={p.onChange}
        items={f.required ? items : [{ value: "", title: t("None"), fixed: true }, ...items]}
      />
    );
  }
  if (f.kind === "weekdays") {
    const chosen = () => p.value.split(",").filter(Boolean);
    return (
      <View class="gap-1">
        <Text class="text-[13px] font-medium text-muted-foreground">{f.label}</Text>
        <Each of={weekdayNames}>
          {(day) => (
            <Toggle
              label={day().charAt(0).toUpperCase() + day().slice(1)}
              checked={chosen().includes(day())}
              onChange={(v) =>
                p.onChange(
                  weekdayNames.filter((x) => (x === day() ? v : chosen().includes(x))).join(","),
                )
              }
            />
          )}
        </Each>
      </View>
    );
  }
  if (f.kind === "assignees") {
    const chosen = () => p.value.split(",").filter(Boolean);
    return (
      <View class="gap-1">
        <Text class="text-[13px] font-medium text-muted-foreground">{f.label}</Text>
        {p.options.length ? null : <Note>{t("No users to assign.")}</Note>}
        <Each of={p.options}>
          {(u) => (
            <Toggle
              label={String(u().display_name || u().username || u().id)}
              checked={chosen().includes(String(u().id))}
              onChange={(v) => {
                const id = String(u().id);
                p.onChange(
                  [...chosen().filter((x) => x !== id), ...(v ? [id] : [])]
                    .toSorted((a, b) => Number(a) - Number(b))
                    .join(","),
                );
              }}
            />
          )}
        </Each>
      </View>
    );
  }
  if (f.kind === "readonly")
    return (
      <View class="gap-1.5">
        <Text class="text-[13px] font-medium text-muted-foreground">{f.label}</Text>
        <Text class="text-[15px] text-foreground">{p.value === "1" ? t("Done") : t("Open")}</Text>
      </View>
    );
  return (
    <View class="gap-2">
      <Field
        label={f.label}
        value={p.value}
        numeric={f.kind === "number"}
        multiline={f.kind === "multiline"}
        onChange={p.onChange}
      />
      {f.kind === "multiline" && hasMarkup(p.value) ? (
        <View class="gap-1">
          <Text class="text-[13px] text-muted-foreground">{t("Formatted preview")}</Text>
          <RichText html={p.value} label={t("%s preview", f.label)} />
        </View>
      ) : null}
    </View>
  );
}

function Records(p: { api: Api; entity: string }) {
  const definition = definitions[p.entity];
  const state = remote((s) =>
    p.api.request<Row[]>(`/api/objects/${p.entity}`, "GET", undefined, s),
  );
  const options = remote(async (s) => {
    const tables = [
      ...new Set(definition.fields.map((f) => f.relation).filter((v): v is string => Boolean(v))),
    ];
    const entries = await Promise.all(
      tables.map(
        async (name) =>
          [name, await p.api.request<Row[]>(optionsPath(name), "GET", undefined, s)] as const,
      ),
    );
    return Object.fromEntries(entries);
  });
  const editing = signal(false);
  const draft = signal<Row>({}),
    id = signal<number | undefined>(undefined),
    query = signal(""),
    deleting = signal<number | null>(null);
  const op = operations(state.refresh);
  function edit(row?: Row) {
    editing.set(true);
    id.set(row ? Number(row.id) : undefined);
    deleting.set(null);
    draft.set(
      Object.fromEntries(
        definition.fields.map((f) => [
          f.key,
          row?.[f.key] == null
            ? (f.initial ?? "")
            : f.kind === "date"
              ? String(row[f.key]).slice(0, 10)
              : String(row[f.key]),
        ]),
      ),
    );
  }
  async function save() {
    const ok = await op.run(async () => {
      const body: Row = {};
      for (const f of definition.fields) {
        if (f.kind === "readonly") continue;
        if (f.when && !f.when(draft())) {
          if (id() != null) body[f.key] = null;
          continue;
        }
        const value = String(draft()![f.key] ?? "").trim();
        if (f.required && !value) throw new Error(t("%s is required.", f.label));
        if (!value) {
          if (id() != null) body[f.key] = null;
          continue;
        }
        const numeric =
          f.kind === "number" ||
          f.kind === "relation" ||
          f.kind === "toggle" ||
          // Choices stored as integers, such as the due date type.
          (f.kind === "choice" && f.choices!.every((c) => /^\d+$/.test(c.value)));
        if (numeric && !Number.isFinite(Number(value)))
          throw new Error(t("%s must be a number.", f.label));
        body[f.key] = numeric ? Number(value) : value;
      }
      await p.api.save(p.entity, body, id());
    }, "Record saved.");
    if (ok) editing.set(false);
  }
  /** The name of a related record, once the related tables have loaded. */
  const related = (table: string, value: unknown) =>
    value == null || value === ""
      ? ""
      : (options.data()?.[table]?.find((r) => String(r.id) === String(value))?.name ?? "");
  const title = (r: Row): string => {
    if (p.entity === "quantity_unit_conversions") {
      const from = related("quantity_units", r.from_qu_id),
        to = related("quantity_units", r.to_qu_id);
      if (from && to) return t("%s to %s", from, to);
    }
    if (p.entity === "recipes_pos")
      return related("products", r.product_id) || t("Ingredient %s", r.id);
    if (p.entity === "recipes_nestings")
      return related("recipes", r.includes_recipe_id) || t("Included recipe %s", r.id);
    return (
      r.name ||
      r.barcode ||
      (r.product_id ? t("Product %s", r.product_id) : `${t(definition.title)} ${r.id}`)
    );
  };
  /** One muted line of what tells records apart, from their own fields. */
  const meta = (r: Row): string => {
    const parts: string[] = [];
    if (p.entity === "products")
      parts.push(
        related("locations", r.location_id),
        related("quantity_units", r.qu_id_stock),
        related("product_groups", r.product_group_id),
      );
    if (p.entity === "locations" && Number(r.is_freezer) === 1) parts.push(t("Freezer"));
    if (p.entity === "meal_plan_sections" && r.time_info) parts.push(String(r.time_info));
    if (r.active != null && Number(r.active) === 0) parts.push(t("Inactive"));
    if (p.entity === "quantity_units" && r.name_plural) parts.push(t("Plural %s", r.name_plural));
    if (p.entity === "quantity_unit_conversions")
      parts.push(`× ${r.factor}`, related("products", r.product_id) || t("All products"));
    if (p.entity === "product_barcodes") parts.push(related("products", r.product_id));
    if (p.entity === "recipes_pos")
      parts.push(
        [r.amount, related("quantity_units", r.qu_id)].filter(Boolean).join(" "),
        related("recipes", r.recipe_id),
      );
    if (p.entity === "recipes_nestings")
      parts.push(
        `In ${related("recipes", r.recipe_id) || "recipe"}`,
        r.servings ? t("%s servings", r.servings) : "",
      );
    if (p.entity === "batteries" && r.used_in) parts.push(String(r.used_in));
    if (r.description) parts.push(plain(r.description));
    return parts.filter(Boolean).join(" · ");
  };
  const visible = () =>
    (state.data() ?? []).filter((r) =>
      [title(r), meta(r)].join(" ").toLowerCase().includes(query().trim().toLowerCase()),
    );
  const loaded = () => !state.loading() && !state.error();
  return (
    <View class="gap-4">
      <View class="gap-3 md:flex-row md:items-center md:justify-between">
        <Subheading
          title={definition.title}
          detail={loaded() ? String(state.data()?.length ?? 0) : undefined}
        />
        <View class="flex-row items-center gap-2">
          <Search
            label="Search records"
            placeholder={t("Search %s", definition.title.toLowerCase())}
            value={query()}
            onChange={(v) => query.set(v)}
          />
          <Action label={t("Add %s", definition.one)} icon="plus" primary onPress={() => edit()} />
        </View>
      </View>
      <Feedback error={op.error()} success={op.success()} />
      <Panel
        open={editing()}
        title={id() == null ? t("New %s", definition.one) : t("Edit %s", definition.one)}
        onClose={() => editing.set(false)}
        busy={op.busy()}
        footer={
          <View class="gap-2">
            <Feedback error={op.error()} success="" />
            <Action
              label="Save record"
              primary
              disabled={op.busy() || options.loading() || Boolean(options.error())}
              onPress={() => void save()}
            />
          </View>
        }
      >
        <LoadState loading={options.loading()} error={options.error()} retry={options.refresh} />
        <Each of={definition.fields.filter((f) => !f.when || f.when(draft()))}>
          {(f) => (
            <View class="gap-3">
              {f().section ? (
                <Text role="header" class="pt-3 text-sm font-semibold text-foreground">
                  {f().section}
                </Text>
              ) : null}
              <FieldControl
                field={f()}
                value={draft()[f().key] ?? ""}
                options={options.data()?.[f().relation ?? ""] ?? []}
                exclude={f().relation === p.entity ? id() : undefined}
                onChange={(v) => draft.set({ ...draft(), [f().key]: v })}
              />
            </View>
          )}
        </Each>
        {p.entity === "equipment" && id() != null ? (
          <Each of={[id()!]}>
            {(equipmentId) => (
              <Manual
                api={p.api}
                id={equipmentId()}
                name={title(state.data()?.find((r) => r.id === equipmentId()) ?? {})}
                file={
                  state.data()?.find((r) => r.id === equipmentId())?.instruction_manual_file_name
                }
                onChange={() => void state.refresh()}
              />
            )}
          </Each>
        ) : null}
      </Panel>
      <LoadState loading={state.loading()} error={state.error()} retry={state.refresh} />
      {loaded() && !state.data()?.length ? (
        <Empty
          title={t("No %s yet", definition.title.toLowerCase())}
          detail={t("Add the first %s and it will be listed here.", definition.one)}
        />
      ) : loaded() && !visible().length ? (
        <Empty
          title="No matches"
          detail={t("Nothing in %s matches “%s”.", definition.title.toLowerCase(), query().trim())}
        >
          <Action label="Clear search" quiet onPress={() => query.set("")} />
        </Empty>
      ) : null}
      <View class="border-t border-border">
        <Each of={loaded() ? visible() : []}>
          {(r) => (
            <View class="border-b border-border">
              <View class="flex-row items-center gap-3 min-h-[60px] md:min-h-[52px] py-2 md:pl-3">
                <View class="flex-1 min-w-0 gap-0.5 md:flex-row md:items-center md:gap-6">
                  <Text
                    style={{ numberOfLines: 1 }}
                    class="text-[15px] md:text-sm font-medium text-foreground md:w-2/5 md:shrink-0"
                  >
                    {title(r())}
                  </Text>
                  {meta(r()) ? (
                    <Text
                      style={{ numberOfLines: 1 }}
                      class="text-[13px] text-muted-foreground tabular-nums min-w-0 md:flex-1"
                    >
                      {meta(r())}
                    </Text>
                  ) : null}
                </View>
                <View class="flex-row items-center md:gap-0.5">
                  <RowAction
                    icon="pencil"
                    label={t("Edit %s", title(r()))}
                    disabled={op.busy()}
                    onPress={() => edit(r())}
                  />
                  <RowAction
                    icon="trash"
                    label={t("Delete %s", title(r()))}
                    disabled={op.busy()}
                    onPress={() => deleting.set(Number(r().id))}
                  />
                </View>
              </View>
              {deleting() === Number(r().id) ? (
                <View class="mb-3 md:mx-3 rounded-lg bg-danger-soft px-3 py-2.5 gap-2 md:flex-row md:items-center md:justify-between">
                  <View class="flex-row items-center gap-2 flex-1 min-w-0">
                    <Icon name="alert" size={15} tint="destructive" />
                    <Text role="alert" class="text-sm text-foreground flex-1">
                      {t("Delete %s? This cannot be undone.", title(r()))}
                    </Text>
                  </View>
                  <View class="flex-row gap-2 justify-end">
                    <Action label="Keep record" quiet onPress={() => deleting.set(null)} />
                    <Action
                      label="Confirm delete"
                      danger
                      icon="trash"
                      disabled={op.busy()}
                      onPress={() =>
                        void op.run(async () => {
                          await p.api.request(`/api/objects/${p.entity}/${r().id}`, "DELETE");
                          deleting.set(null);
                        }, "Record deleted.")
                      }
                    />
                  </View>
                </View>
              ) : null}
            </View>
          )}
        </Each>
      </View>
    </View>
  );
}
