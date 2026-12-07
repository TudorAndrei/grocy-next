import { signal, Text, View } from "nsh";
import { Api, type Row } from "../api";
import { remote, operations, LoadState } from "../data";
import {
  Action,
  Choice,
  DateField,
  Empty,
  Heading,
  ItemRow,
  Note,
  Segments,
  Subheading,
  Tabs,
  Feedback,
} from "../ui";
import { dateISO, money, quantity, shortDate, when, plain } from "../format";
import { t, raw } from "../i18n";
import { currency, undoCharge, undoExecution, userName } from "../queries";

/** How many journal rows appear before "Show more". */
const PAGE = 50;
const views = ["Bookings", "Summary", "Spending", "Chores done", "Battery charges"];
/** The journal routes keep a window of months, counted back from today. */
const periods = [
  { value: "1", label: "Month" },
  { value: "6", label: "6 months" },
  { value: "12", label: "Year" },
  { value: "24", label: "2 years" },
];
/** Each booking type's name and the label of its undo action. */
const types: Record<string, { name: string; undo: string }> = {
  purchase: { name: "Purchased", undo: "Undo purchased %s" },
  consume: { name: "Consumed", undo: "Undo consumed %s" },
  "product-opened": { name: "Opened", undo: "Undo opened %s" },
  transfer_from: { name: "Moved out", undo: "Undo moved out %s" },
  transfer_to: { name: "Moved in", undo: "Undo moved in %s" },
  "inventory-correction": { name: "Inventory correction", undo: "Undo inventory correction %s" },
  "self-production": { name: "Produced", undo: "Undo produced %s" },
  "stock-edit-new": { name: "Entry edited", undo: "Undo entry edited %s" },
  "stock-edit-old": { name: "Entry before edit", undo: "Undo entry before edit %s" },
};
const typeLabel = (kind: unknown) => t(types[String(kind)]?.name ?? String(kind ?? "Booking"));
const undoLabel = (r: Row) =>
  t(
    types[String(r.transaction_type)]?.undo ?? "Undo booking of %s",
    r.product_name ?? t("this product"),
  );
const all = (title: string) => ({ value: "all", title, fixed: true });

/** A journal row's amount with the unit names the row carries. */
const booked = (r: Row) => quantity(r.amount, { name: r.qu_name, name_plural: r.qu_name_plural });
function query(parameters: Record<string, string>): string {
  const pairs = Object.entries(parameters).filter(([, v]) => v && v !== "all");
  return pairs.length ? `?${pairs.map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&")}` : "";
}

export function Journal(p: { api: Api }) {
  const view = signal("Bookings");
  return (
    <View class="gap-5">
      <View class="gap-1">
        <View class="flex-row items-center min-h-11">
          <Heading title="Journal" />
        </View>
        <Note>{t("What changed in stock and around the house, and what purchases cost.")}</Note>
      </View>
      <Tabs items={views} value={view()} onChange={(v) => view.set(v)} />
      <Each of={[view()]}>
        {(v) =>
          v() === "Bookings" ? (
            <StockJournal api={p.api} />
          ) : v() === "Summary" ? (
            <Summary api={p.api} />
          ) : v() === "Spending" ? (
            <Spending api={p.api} />
          ) : (
            <HouseholdJournal api={p.api} kind={v() === "Chores done" ? "chore" : "battery"} />
          )
        }
      </Each>
    </View>
  );
}

function ShowMore(p: { shown: number; total: number; onPress: () => void }) {
  return p.total > p.shown ? (
    <View class="flex-row items-center justify-between gap-3 pt-1">
      <Note>{t("Showing %s of %s", p.shown, p.total)}</Note>
      <Action
        label={["Show %s more", Math.min(PAGE, p.total - p.shown)]}
        quiet
        onPress={p.onPress}
      />
    </View>
  ) : null;
}

function StockJournal(p: { api: Api }) {
  const months = signal("6"),
    product = signal("all"),
    type = signal("all"),
    shown = signal(PAGE);
  const state = remote((s) =>
    p.api.v2("/api/v2/stock/journal", {
      search: query({ months: months(), product: product() }),
      signal: s,
    }),
  );
  const op = operations(state.refresh);
  const reload = () => {
    shown.set(PAGE);
    void state.refresh();
  };
  const rows = () =>
    ((state.data()?.rows ?? []) as Row[]).filter(
      (r) => type() === "all" || r.transaction_type === type(),
    );
  const filtered = () => product() !== "all" || type() !== "all";
  return (
    <View class="gap-4">
      <View class="gap-3">
        <Segments
          label="Period"
          items={periods}
          fixed
          value={months()}
          onChange={(v) => {
            months.set(v);
            reload();
          }}
        />
        <View class="gap-3 md:flex-row">
          <View class="md:w-64">
            <Choice
              label="Product"
              value={product()}
              items={[
                all("All products"),
                ...((state.data()?.products ?? []) as Row[]).map((r) => ({
                  value: String(r.id),
                  title: r.name ?? t("Product %s", r.id),
                })),
              ]}
              onChange={(v) => {
                product.set(v || "all");
                reload();
              }}
            />
          </View>
          <View class="md:w-64">
            <Choice
              label="Booking type"
              value={type()}
              items={[
                all("All types"),
                ...((state.data()?.transaction_types ?? Object.keys(types)) as string[]).map(
                  (kind) => ({ value: kind, title: typeLabel(kind) }),
                ),
              ]}
              onChange={(v) => {
                type.set(v || "all");
                shown.set(PAGE);
              }}
            />
          </View>
        </View>
      </View>
      <Feedback error={op.error()} success={op.success()} />
      <LoadState of={state} />
      {state.loaded() ? <Subheading title="Stock bookings" detail={String(rows().length)} /> : null}
      {state.loaded() && !rows().length ? (
        <Empty
          title={filtered() ? "No matching bookings" : "No bookings in this period"}
          detail={
            filtered()
              ? "Nothing in this period matches the product and type chosen."
              : "Purchases, use, moves and counts are listed here as they happen."
          }
        >
          {filtered() ? (
            <Action
              label="Clear filters"
              quiet
              onPress={() => {
                type.set("all");
                product.set("all");
                reload();
              }}
            />
          ) : null}
        </Empty>
      ) : null}
      <View class="border-t border-border" style={{ display: rows().length ? "flex" : "none" }}>
        <Each of={state.loaded() ? rows().slice(0, shown()) : []}>
          {(r) => (
            <ItemRow
              title={r().product_name ?? t("Product %s", r().product_id)}
              meta={[
                typeLabel(r().transaction_type),
                r().location_name,
                Number(r().spoiled) ? t("Spoiled") : "",
                Number(r().undone) ? t("Undone %s", when(r().undone_timestamp)).trim() : "",
                r().user_display_name,
                plain(r().note),
              ]
                .filter(Boolean)
                .join(" · ")}
              figure={booked(r())}
              time={when(r().row_created_timestamp)}
              muted={Boolean(Number(r().undone))}
              busy={op.busy()}
              undo={
                Number(r().undone)
                  ? undefined
                  : {
                      label: raw(undoLabel(r())),
                      text: [
                        "Undo this booking of %s? Stock returns to how it was before it, and bookings made with it (such as both sides of a move) are undone too.",
                        r().product_name ?? t("this product"),
                      ],
                      keep: "Keep it",
                      run: () =>
                        op.run(
                          () => p.api.request(`/api/stock/bookings/${r().id}/undo`, "POST"),
                          "Booking undone.",
                        ),
                    }
              }
            />
          )}
        </Each>
      </View>
      {state.loaded() ? (
        <ShowMore
          shown={Math.min(shown(), rows().length)}
          total={rows().length}
          onPress={() => shown.set(shown() + PAGE)}
        />
      ) : null}
    </View>
  );
}

function Summary(p: { api: Api }) {
  const product = signal("all"),
    type = signal("all"),
    shown = signal(PAGE);
  const state = remote((s) =>
    p.api.v2("/api/v2/stock/journal/summary", {
      search: query({ product_id: product(), transaction_type: type() }),
      signal: s,
    }),
  );
  const reload = () => {
    shown.set(PAGE);
    void state.refresh();
  };
  const rows = () =>
    ((state.data()?.rows ?? []) as Row[]).toSorted(
      (a, b) =>
        String(a.product_name ?? "").localeCompare(String(b.product_name ?? "")) ||
        typeLabel(a.transaction_type).localeCompare(typeLabel(b.transaction_type)),
    );
  return (
    <View class="gap-4">
      <Note>{t("Total quantity booked for each product, by booking type and person.")}</Note>
      <View class="gap-3 md:flex-row">
        <View class="md:w-64">
          <Choice
            label="Product"
            value={product()}
            items={[
              all("All products"),
              ...((state.data()?.products ?? []) as Row[]).map((r) => ({
                value: String(r.id),
                title: r.name ?? t("Product %s", r.id),
              })),
            ]}
            onChange={(v) => {
              product.set(v || "all");
              reload();
            }}
          />
        </View>
        <View class="md:w-64">
          <Choice
            label="Booking type"
            value={type()}
            items={[
              all("All types"),
              ...((state.data()?.transaction_types ?? Object.keys(types)) as string[]).map(
                (kind) => ({
                  value: kind,
                  title: typeLabel(kind),
                }),
              ),
            ]}
            onChange={(v) => {
              type.set(v || "all");
              reload();
            }}
          />
        </View>
      </View>
      <LoadState of={state} />
      {state.loaded() && !rows().length ? (
        <Empty
          title="Nothing to total yet"
          detail="Totals appear once products have been booked in or out of stock."
        />
      ) : null}
      <View class="border-t border-border" style={{ display: rows().length ? "flex" : "none" }}>
        <Each of={state.loaded() ? rows().slice(0, shown()) : []}>
          {(r) => (
            <View class="flex-row items-center gap-3 min-h-[60px] md:min-h-[52px] py-2 border-b border-border">
              <View class="flex-1 min-w-0 gap-0.5">
                <Text
                  style={{ numberOfLines: 1 }}
                  class="text-[15px] md:text-sm font-medium text-foreground"
                >
                  {r().product_name ?? t("Product %s", r().product_id)}
                </Text>
                <Text style={{ numberOfLines: 1 }} class="text-[13px] text-muted-foreground">
                  {[typeLabel(r().transaction_type), r().user_display_name]
                    .filter(Boolean)
                    .join(" · ")}
                </Text>
              </View>
              <Text class="text-[15px] md:text-sm font-medium tabular-nums text-foreground">
                {booked(r())}
              </Text>
            </View>
          )}
        </Each>
      </View>
      {state.loaded() ? (
        <ShowMore
          shown={Math.min(shown(), rows().length)}
          total={rows().length}
          onPress={() => shown.set(shown() + PAGE)}
        />
      ) : null}
    </View>
  );
}

const groupings = [
  { value: "product", label: "Products" },
  { value: "productgroup", label: "Product groups" },
  { value: "store", label: "Stores" },
];
function Spending(p: { api: Api }) {
  const today = dateISO();
  const start = signal(`${today.slice(0, 8)}01`),
    end = signal(today),
    group = signal("product"),
    productGroup = signal("all");
  const invalid = () => Boolean(start() && end() && start() > end());
  const state = remote(async (s) => {
    const [report, code] = await Promise.all([
      p.api.v2("/api/v2/stock/reports/spendings", {
        search: query({
          start_date: start(),
          end_date: end(),
          group_by: group(),
          product_group: group() === "product" ? productGroup() : "",
        }),
        signal: s,
      }),
      currency(p.api),
    ]);
    return { report, currency: code };
  });
  const reload = () => {
    if (!invalid()) void state.refresh();
  };
  const spent = (value: number) => money(value, state.data()?.currency);
  const fallback = () =>
    group() === "store" ? t("No store") : group() === "productgroup" ? t("No group") : t("Product");
  const rows = () =>
    ((state.data()?.report.rows ?? []) as Row[])
      .map((r): Row => ({ ...r, total: Number(r.total) || 0 }))
      .toSorted((a, b) => b.total - a.total);
  const total = () => rows().reduce((sum, r) => sum + r.total, 0);
  const largest = () => Math.max(0, ...rows().map((r) => r.total));
  const loaded = () => state.loaded() && !invalid();
  return (
    <View class="gap-4">
      <View class="gap-3">
        <View class="flex-row gap-3">
          <View class="flex-1 md:flex-none md:w-48">
            <DateField
              label="From"
              value={start()}
              onChange={(v) => {
                start.set(v);
                reload();
              }}
            />
          </View>
          <View class="flex-1 md:flex-none md:w-48">
            <DateField
              label="To"
              value={end()}
              onChange={(v) => {
                end.set(v);
                reload();
              }}
            />
          </View>
        </View>
        <Segments
          label="Group by"
          items={groupings}
          fixed
          value={group()}
          onChange={(v) => {
            group.set(v);
            reload();
          }}
        />
        {group() === "product" ? (
          <View class="md:w-64">
            <Choice
              label="Product group"
              value={productGroup()}
              items={[
                all("All groups"),
                { value: "ungrouped", title: "No group", fixed: true },
                ...((state.data()?.report.product_groups ?? []) as Row[]).map((r) => ({
                  value: String(r.id),
                  title: r.name ?? t("Group %s", r.id),
                })),
              ]}
              onChange={(v) => {
                productGroup.set(v || "all");
                reload();
              }}
            />
          </View>
        ) : null}
      </View>
      {invalid() ? <Note error>{t("Choose a start date on or before the end date.")}</Note> : null}
      {invalid() ? null : <LoadState of={state} />}
      {loaded() ? (
        <View class="flex-row items-baseline justify-between gap-3">
          <Subheading title="Total spent" detail={`${shortDate(start())} – ${shortDate(end())}`} />
          <Text class="text-[22px] font-semibold tabular-nums text-foreground">
            {spent(total())}
          </Text>
        </View>
      ) : null}
      {loaded() && !rows().length ? (
        <Empty
          title="No purchases in this period"
          detail="Purchases with a price are added up here."
        />
      ) : null}
      <View
        class="border-t border-border"
        style={{ display: loaded() && rows().length ? "flex" : "none" }}
      >
        <Each of={loaded() ? rows() : []}>
          {(r) => (
            <View class="py-3 gap-2 border-b border-border">
              <View class="flex-row items-baseline justify-between gap-3">
                <View class="flex-1 min-w-0">
                  <Text
                    style={{ numberOfLines: 1 }}
                    class="text-[15px] md:text-sm font-medium text-foreground"
                  >
                    {r().name ?? fallback()}
                  </Text>
                  {group() === "product" && r().group_name ? (
                    <Text style={{ numberOfLines: 1 }} class="text-[13px] text-muted-foreground">
                      {r().group_name}
                    </Text>
                  ) : null}
                </View>
                <Text class="text-[15px] md:text-sm font-medium tabular-nums text-foreground">
                  {spent(r().total)}
                </Text>
                <Text class="w-12 text-right text-[13px] tabular-nums text-muted-foreground">
                  {total() > 0 ? `${Math.round((r().total / total()) * 100)}%` : ""}
                </Text>
              </View>
              <View class="h-1 rounded-full bg-secondary">
                <View
                  class="h-1 rounded-full bg-ink-soft"
                  style={{
                    width: `${largest() > 0 ? Math.max(0, (r().total / largest()) * 100) : 0}%`,
                  }}
                />
              </View>
            </View>
          )}
        </Each>
      </View>
    </View>
  );
}

/** What differs between the chore and battery journals. */
const household = {
  chore: {
    route: "/api/v2/chores/journal",
    months: "12",
    name: "Chore",
    numbered: "Chore %s",
    unnamed: "this chore",
    all: "All chores",
    heading: "Completions",
    empty: "No chores done in this period",
    emptyDetail: "Each time a chore is done or skipped, it is listed here.",
    state: (r: Row) => (Number(r.skipped) ? t("Skipped") : t("Done")),
    undoLabel: "Undo completion of %s",
    undoText: "Undo this completion of %s? Its next due date is worked out again.",
    undo: undoExecution,
    undone: "Completion undone.",
  },
  battery: {
    route: "/api/v2/batteries/journal",
    months: "24",
    name: "Battery",
    numbered: "Battery %s",
    unnamed: "this battery",
    all: "All batteries",
    heading: "Charges",
    empty: "No charges in this period",
    emptyDetail: "Each time a battery is charged, it is listed here.",
    state: () => t("Charged"),
    undoLabel: "Undo charge of %s",
    undoText: "Undo this charge of %s? Its next charge date is worked out again.",
    undo: undoCharge,
    undone: "Charge undone.",
  },
} as const;

function HouseholdJournal(p: { api: Api; kind: keyof typeof household }) {
  const kind = household[p.kind];
  const months = signal<string>(kind.months),
    record = signal("all"),
    shown = signal(PAGE);
  const state = remote((s) =>
    p.api.v2(kind.route, {
      search: query({ months: months(), [p.kind]: record() }),
      signal: s,
    }),
  );
  const op = operations(state.refresh);
  const reload = () => {
    shown.set(PAGE);
    void state.refresh();
  };
  const rows = () => (state.data()?.rows ?? []) as Row[];
  const person = (id: unknown) =>
    userName(((state.data()?.users ?? []) as Row[]).find((u) => String(u.id) === String(id)));
  const named = (name: unknown, id: unknown) => String(name ?? t(kind.numbered, id));
  return (
    <View class="gap-4">
      <View class="gap-3">
        <Segments
          label="Period"
          items={periods}
          fixed
          value={months()}
          onChange={(v) => {
            months.set(v);
            reload();
          }}
        />
        <View class="md:w-64">
          <Choice
            label={kind.name}
            value={record()}
            items={[
              all(kind.all),
              ...((state.data()?.records ?? []) as Row[]).map((r) => ({
                value: String(r.id),
                title: named(r.name, r.id),
              })),
            ]}
            onChange={(v) => {
              record.set(v || "all");
              reload();
            }}
          />
        </View>
      </View>
      <Feedback error={op.error()} success={op.success()} />
      <LoadState of={state} />
      {state.loaded() ? <Subheading title={kind.heading} detail={String(rows().length)} /> : null}
      {state.loaded() && !rows().length ? (
        <Empty title={kind.empty} detail={kind.emptyDetail} />
      ) : null}
      <View class="border-t border-border" style={{ display: rows().length ? "flex" : "none" }}>
        <Each of={state.loaded() ? rows().slice(0, shown()) : []}>
          {(r) => (
            <ItemRow
              title={named(r().record_name, r().record_id)}
              meta={[
                kind.state(r()),
                p.kind === "chore" ? person(r().done_by_user_id) : "",
                r().scheduled_execution_time
                  ? t(
                      "Scheduled %s",
                      when(r().scheduled_execution_time, Boolean(Number(r().track_date_only))),
                    )
                  : "",
                Number(r().undone) ? t("Undone %s", when(r().undone_timestamp)).trim() : "",
              ]
                .filter(Boolean)
                .join(" · ")}
              time={when(r().tracked_time, Boolean(Number(r().track_date_only)))}
              muted={Boolean(Number(r().undone))}
              busy={op.busy()}
              undo={
                Number(r().undone)
                  ? undefined
                  : {
                      label: [kind.undoLabel, r().record_name ?? t(kind.unnamed)],
                      text: [kind.undoText, r().record_name ?? t(kind.unnamed)],
                      keep: "Keep it",
                      run: () =>
                        op.run(() => p.api.request(kind.undo(r().id), "POST"), kind.undone),
                    }
              }
            />
          )}
        </Each>
      </View>
      {state.loaded() ? (
        <ShowMore
          shown={Math.min(shown(), rows().length)}
          total={rows().length}
          onPress={() => shown.set(shown() + PAGE)}
        />
      ) : null}
    </View>
  );
}
