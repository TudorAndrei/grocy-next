import { signal, Text, View } from "nsh";
import { Api, plain, type Row } from "../api";
import { remote, operations, Feedback, LoadState } from "../data";
import {
  Action,
  Choice,
  DateField,
  Empty,
  Heading,
  Icon,
  Note,
  Segments,
  Subheading,
  Tabs,
  dateISO,
  shortDate,
} from "../ui";
import { dateLocale, t } from "../i18n";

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
const types: Record<string, string> = {
  purchase: "Purchased",
  consume: "Consumed",
  "product-opened": "Opened",
  transfer_from: "Moved out",
  transfer_to: "Moved in",
  "inventory-correction": "Inventory correction",
  "self-production": "Produced",
  "stock-edit-new": "Entry edited",
  "stock-edit-old": "Entry before edit",
};
const typeLabel = (kind: unknown) => t(types[String(kind)] ?? String(kind ?? "Booking"));
const all = (title: string) => ({ value: "all", title, fixed: true });

/** "1.5 packs", "-2 litres": the figure with the unit it is counted in. */
function quantity(amount: unknown, one: unknown, many: unknown): string {
  const n = Number(amount);
  const figure = Number.isFinite(n) ? String(Number(n.toFixed(4))) : String(amount ?? "");
  const unit = Math.abs(n) === 1 ? one : (many ?? one);
  return unit ? `${figure} ${unit}` : figure;
}
/** "3 Nov 14:20", or the date alone when only the day is tracked. */
function when(value: unknown, dateOnly = false): string {
  const text = String(value ?? "");
  if (!text) return "";
  const time = text.slice(11, 16);
  return dateOnly || !time || time === "00:00" ? shortDate(text) : `${shortDate(text)} ${time}`;
}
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

/** One hairline row: what, its details, then the figure and when it happened. */
function JournalRow(p: {
  title: string;
  meta: string;
  figure?: string;
  time: string;
  undone: boolean;
  undoLabel?: string;
  confirming: boolean;
  busy: boolean;
  onUndo?: () => void;
  onKeep: () => void;
  onConfirm: () => void;
  confirmText: string;
}) {
  return (
    <View class="border-b border-border">
      <View class="flex-row items-center gap-3 min-h-[60px] md:min-h-[52px] py-2">
        <View class="flex-1 min-w-0 gap-0.5">
          <Text
            style={{ numberOfLines: 1 }}
            class={`text-[15px] md:text-sm font-medium ${p.undone ? "text-muted-foreground" : "text-foreground"}`}
          >
            {p.title}
          </Text>
          {p.meta ? (
            <Text style={{ numberOfLines: 2 }} class="text-[13px] text-muted-foreground">
              {p.meta}
            </Text>
          ) : null}
        </View>
        <View class="items-end gap-0.5 shrink-0">
          {p.figure ? (
            <Text
              class={`text-[15px] md:text-sm tabular-nums ${p.undone ? "text-muted-foreground" : "font-medium text-foreground"}`}
            >
              {p.figure}
            </Text>
          ) : null}
          <Text class="text-[13px] tabular-nums text-muted-foreground">{p.time}</Text>
        </View>
        {p.onUndo ? (
          <Action
            label="Undo"
            icon="undo"
            compact
            accessibilityLabel={p.undoLabel}
            disabled={p.busy}
            onPress={p.onUndo}
          />
        ) : null}
      </View>
      {p.confirming ? (
        <View class="mb-3 rounded-lg bg-danger-soft px-3 py-2.5 gap-2 md:flex-row md:items-center md:justify-between">
          <View class="flex-row items-center gap-2 flex-1 min-w-0">
            <Icon name="alert" size={15} tint="destructive" />
            <Text role="alert" class="text-sm text-foreground flex-1">
              {p.confirmText}
            </Text>
          </View>
          <View class="flex-row gap-2 justify-end">
            <Action label="Keep it" quiet onPress={p.onKeep} />
            <Action
              label="Confirm undo"
              danger
              icon="undo"
              disabled={p.busy}
              onPress={p.onConfirm}
            />
          </View>
        </View>
      ) : null}
    </View>
  );
}

function ShowMore(p: { shown: number; total: number; onPress: () => void }) {
  return p.total > p.shown ? (
    <View class="flex-row items-center justify-between gap-3 pt-1">
      <Note>{t("Showing %s of %s", p.shown, p.total)}</Note>
      <Action
        label={t("Show %s more", Math.min(PAGE, p.total - p.shown))}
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
    shown = signal(PAGE),
    confirming = signal<number | null>(null);
  const state = remote((s) =>
    p.api.request<Row>(
      `/api/v2/stock/journal${query({ months: months(), product: product() })}`,
      "GET",
      undefined,
      s,
    ),
  );
  const op = operations(state.refresh);
  const reload = () => {
    shown.set(PAGE);
    confirming.set(null);
    void state.refresh();
  };
  const rows = () =>
    ((state.data()?.rows ?? []) as Row[]).filter(
      (r) => type() === "all" || r.transaction_type === type(),
    );
  const loaded = () => !state.loading() && !state.error();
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
      <LoadState loading={state.loading()} error={state.error()} retry={state.refresh} />
      {loaded() ? <Subheading title="Stock bookings" detail={String(rows().length)} /> : null}
      {loaded() && !rows().length ? (
        <Empty
          title={filtered() ? t("No matching bookings") : t("No bookings in this period")}
          detail={
            filtered()
              ? t("Nothing in this period matches the product and type chosen.")
              : t("Purchases, use, moves and counts are listed here as they happen.")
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
        <Each of={loaded() ? rows().slice(0, shown()) : []}>
          {(r) => (
            <JournalRow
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
              figure={quantity(r().amount, r().qu_name, r().qu_name_plural)}
              time={when(r().row_created_timestamp)}
              undone={Boolean(Number(r().undone))}
              undoLabel={t(
                "Undo %s %s",
                typeLabel(r().transaction_type).toLowerCase(),
                r().product_name ?? "",
              ).trim()}
              onUndo={Number(r().undone) ? undefined : () => confirming.set(Number(r().id))}
              confirming={confirming() === Number(r().id)}
              busy={op.busy()}
              onKeep={() => confirming.set(null)}
              confirmText={t(
                "Undo this booking of %s? Stock returns to how it was before it, and bookings made with it (such as both sides of a move) are undone too.",
                r().product_name ?? t("this product"),
              )}
              onConfirm={() =>
                void op.run(async () => {
                  await p.api.post(`/api/stock/bookings/${r().id}/undo`);
                  confirming.set(null);
                }, "Booking undone.")
              }
            />
          )}
        </Each>
      </View>
      {loaded() ? (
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
    p.api.request<Row>(
      `/api/v2/stock/journal/summary${query({ product_id: product(), transaction_type: type() })}`,
      "GET",
      undefined,
      s,
    ),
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
  const loaded = () => !state.loading() && !state.error();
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
      <LoadState loading={state.loading()} error={state.error()} retry={state.refresh} />
      {loaded() && !rows().length ? (
        <Empty
          title="Nothing to total yet"
          detail="Totals appear once products have been booked in or out of stock."
        />
      ) : null}
      <View class="border-t border-border" style={{ display: rows().length ? "flex" : "none" }}>
        <Each of={loaded() ? rows().slice(0, shown()) : []}>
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
                {quantity(r().amount, r().qu_name, r().qu_name_plural)}
              </Text>
            </View>
          )}
        </Each>
      </View>
      {loaded() ? (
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
    const [report, config] = await Promise.all([
      p.api.request<Row>(
        `/api/v2/stock/reports/spendings${query({
          start_date: start(),
          end_date: end(),
          group_by: group(),
          product_group: group() === "product" ? productGroup() : "",
        })}`,
        "GET",
        undefined,
        s,
      ),
      p.api.request<Row>("/api/system/config", "GET", undefined, s).catch(() => ({}) as Row),
    ]);
    return { report, currency: String(config.CURRENCY ?? "") };
  });
  const reload = () => {
    if (!invalid()) void state.refresh();
  };
  const money = (value: number) => {
    const currency = state.data()?.currency;
    try {
      if (currency) return value.toLocaleString(dateLocale(), { style: "currency", currency });
    } catch {
      // An unknown currency code falls back to a plain figure.
    }
    return value.toLocaleString(dateLocale(), {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  };
  const fallback = () =>
    group() === "store" ? t("No store") : group() === "productgroup" ? t("No group") : t("Product");
  const rows = () =>
    ((state.data()?.report.rows ?? []) as Row[])
      .map((r): Row => ({ ...r, total: Number(r.total) || 0 }))
      .toSorted((a, b) => b.total - a.total);
  const total = () => rows().reduce((sum, r) => sum + r.total, 0);
  const largest = () => Math.max(0, ...rows().map((r) => r.total));
  const loaded = () => !state.loading() && !state.error() && !invalid();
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
      <LoadState
        loading={state.loading() && !invalid()}
        error={invalid() ? "" : state.error()}
        retry={state.refresh}
      />
      {loaded() ? (
        <View class="flex-row items-baseline justify-between gap-3">
          <Subheading title="Total spent" detail={`${shortDate(start())} – ${shortDate(end())}`} />
          <Text class="text-[22px] font-semibold tabular-nums text-foreground">
            {money(total())}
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
                  {money(r().total)}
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

function HouseholdJournal(p: { api: Api; kind: "chore" | "battery" }) {
  const chore = p.kind === "chore";
  const months = signal(chore ? "12" : "24"),
    record = signal("all"),
    shown = signal(PAGE),
    confirming = signal<number | null>(null);
  const state = remote((s) =>
    p.api.request<Row>(
      `/api/v2/${chore ? "chores" : "batteries"}/journal${query({ months: months(), [p.kind]: record() })}`,
      "GET",
      undefined,
      s,
    ),
  );
  const op = operations(state.refresh);
  const reload = () => {
    shown.set(PAGE);
    confirming.set(null);
    void state.refresh();
  };
  const rows = () => (state.data()?.rows ?? []) as Row[];
  const person = (id: unknown) => {
    const user = ((state.data()?.users ?? []) as Row[]).find((u) => String(u.id) === String(id));
    return user ? String(user.display_name || user.username || "") : "";
  };
  const loaded = () => !state.loading() && !state.error();
  const noun = chore ? "chore" : "battery";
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
            label={chore ? t("Chore") : t("Battery")}
            value={record()}
            items={[
              all(chore ? t("All chores") : t("All batteries")),
              ...((state.data()?.records ?? []) as Row[]).map((r) => ({
                value: String(r.id),
                title: r.name ?? `${noun} ${r.id}`,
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
      <LoadState loading={state.loading()} error={state.error()} retry={state.refresh} />
      {loaded() ? (
        <Subheading
          title={chore ? t("Completions") : t("Charges")}
          detail={String(rows().length)}
        />
      ) : null}
      {loaded() && !rows().length ? (
        <Empty
          title={chore ? t("No chores done in this period") : t("No charges in this period")}
          detail={
            chore
              ? t("Each time a chore is done or skipped, it is listed here.")
              : t("Each time a battery is charged, it is listed here.")
          }
        />
      ) : null}
      <View class="border-t border-border" style={{ display: rows().length ? "flex" : "none" }}>
        <Each of={loaded() ? rows().slice(0, shown()) : []}>
          {(r) => (
            <JournalRow
              title={r().record_name ?? `${chore ? t("Chore") : t("Battery")} ${r().record_id}`}
              meta={[
                chore ? (Number(r().skipped) ? t("Skipped") : t("Done")) : t("Charged"),
                chore ? person(r().done_by_user_id) : "",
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
              undone={Boolean(Number(r().undone))}
              undoLabel={
                chore
                  ? t("Undo completion of %s", r().record_name ?? noun)
                  : t("Undo charge of %s", r().record_name ?? noun)
              }
              onUndo={Number(r().undone) ? undefined : () => confirming.set(Number(r().id))}
              confirming={confirming() === Number(r().id)}
              busy={op.busy()}
              onKeep={() => confirming.set(null)}
              confirmText={
                chore
                  ? t(
                      "Undo this completion of %s? Its next due date is worked out again.",
                      r().record_name ?? t("this chore"),
                    )
                  : t(
                      "Undo this charge of %s? Its next charge date is worked out again.",
                      r().record_name ?? t("this battery"),
                    )
              }
              onConfirm={() =>
                void op.run(
                  async () => {
                    await p.api.post(
                      chore
                        ? `/api/chores/executions/${r().id}/undo`
                        : `/api/batteries/charge-cycles/${r().id}/undo`,
                    );
                    confirming.set(null);
                  },
                  chore ? t("Completion undone.") : t("Charge undone."),
                )
              }
            />
          )}
        </Each>
      </View>
      {loaded() ? (
        <ShowMore
          shown={Math.min(shown(), rows().length)}
          total={rows().length}
          onPress={() => shown.set(shown() + PAGE)}
        />
      ) : null}
    </View>
  );
}
