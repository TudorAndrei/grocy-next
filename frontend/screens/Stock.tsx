import { signal, Text, View } from "nsh";
import { Button } from "nsh/base";
import { Api, type Row } from "../api";
import { consumeAmount, dueSoon } from "../settings";
import { remote, onWrite, operations, LoadState } from "../data";
import {
  Action,
  Choice,
  Count,
  Empty,
  Heading,
  Icon,
  Note,
  Panel,
  Search,
  Segments,
  dueTone,
  focusRing,
  wide,
  Feedback,
} from "../ui";
import {
  calendarDate,
  dueDays,
  dueIn,
  figure,
  findUnit,
  isNever,
  relativeDays,
  unitName,
} from "../format";
import { Nutrition } from "./Nutrition";
import { Ruler, type RulerItem } from "./Ruler";
import { barcodeEntry } from "./StockBarcode";
import { productSheet } from "./StockSheet";
import { LocationContents } from "./StockTools";
import { t, tn } from "../i18n";
import {
  belowMin,
  bookStock,
  dueSoonByDate,
  nutritionProposals,
  overdueByDate,
  routes,
  getRows,
  inStock,
  stockVolatile,
  undoTransaction,
} from "../queries";

/** Days to best before for products in stock; null when undated or never due. */
const daysLeft = (r: Row) => (inStock(r) ? dueDays(r.best_before_date) : null);
const byName = (a: Row, b: Row) => String(a.product_name).localeCompare(String(b.product_name));
/** Days to best before for sorting and thresholds: undated and empty products come last. */
const dueOrder = (r: Row) => (inStock(r) ? dueIn(r.best_before_date) : Infinity);
const urgency = (a: Row, b: Row) => dueOrder(a) - dueOrder(b) || byName(a, b);
const attention = (r: Row) =>
  Number(r.amount) < Number(r.min_stock_amount) || dueOrder(r) <= dueSoon("stock");

/**
 * One status filter, two views of it: the urgent statuses are segments above
 * the list; every status, with location, group and sort, is in "Filter and sort".
 */
const statuses: { value: string; title: string; short?: string; test: (r: Row) => boolean }[] = [
  { value: "all", title: "All products", short: "All", test: () => true },
  { value: "attention", title: "Needs attention", test: attention },
  // The server's volatile lists decide when they have loaded; the dates decide until then.
  {
    value: "overdue",
    title: "Overdue",
    test: (r) => (r.volatile ? r.volatile.overdue : overdueByDate(r)),
  },
  { value: "expired", title: "Expired", test: (r) => Boolean(r.volatile?.expired) },
  {
    value: "due",
    title: "Due soon",
    test: (r) => (r.volatile ? r.volatile.due : dueSoonByDate(r)),
  },
  {
    value: "low",
    title: "Below minimum",
    short: "Below min",
    test: (r) => (r.volatile ? r.volatile.missing : belowMin(r)),
  },
  { value: "in", title: "In stock", test: inStock },
  { value: "out", title: "Out of stock", test: (r) => !inStock(r) },
];
/** Statuses that earn a segment while they have products in them. */
const urgent = ["attention", "overdue", "expired", "due", "low"];
const sorts = [
  { value: "urgency", title: "Urgency" },
  { value: "name", title: "Product name" },
  { value: "due", title: "Best-before date" },
  { value: "quantity", title: "Stock quantity" },
];
const sortTitle = (value: string) => sorts.find((s) => s.value === value)?.title.toLowerCase();

/** The best-before cell of a product in stock: no date, never due, or a date. */
const bestBefore = (r: Row): { kind: "none" | "never" | "date"; text: string } | null => {
  if (!inStock(r)) return null;
  const value = r.best_before_date as string | undefined;
  if (!value) return { kind: "none", text: t("No date") };
  if (isNever(value)) return { kind: "never", text: t("Never") };
  return { kind: "date", text: calendarDate(value) };
};

/** Urgent dates (overdue or due soon) are drawn heavier in the desktop column. */
const urgentDate = (d: number | null) => d != null && d <= dueSoon("stock");

/** Phone meta: urgent dates as relative words, others as the date. */
const phoneDue = (r: Row) => {
  const d = daysLeft(r);
  if (!inStock(r)) return "";
  if (d == null) return bestBefore(r)?.kind === "never" ? "" : t("no date");
  if (d < 0) return t("expired %s", relativeDays(d));
  if (d <= dueSoon("stock")) return relativeDays(d);
  return calendarDate(r.best_before_date);
};

const MinNote = (q: { r: Row }) => (
  <View class="flex-row items-center gap-1.5">
    <Text class="text-xs text-muted-foreground tabular-nums">
      {t(
        "min %s %s",
        figure(q.r.min_stock_amount),
        unitName(q.r.stockUnit, Number(q.r.min_stock_amount)),
      ).trim()}
    </Text>
    <View class="hidden md:flex w-11 h-[3px] rounded-full bg-border overflow-hidden">
      <View
        class="h-full rounded-full bg-ink-soft"
        style={{
          width: `${Math.max(0, Math.min(100, (Number(q.r.amount) / Number(q.r.min_stock_amount)) * 100))}%`,
        }}
      />
    </View>
  </View>
);

const columns = () => (
  <View class="hidden md:flex flex-row items-center gap-2 h-[34px] border-b border-input">
    <View class="flex-1 min-w-0 flex-row items-center gap-4 pl-3">
      <Text class="flex-[2] min-w-0 text-[13px] font-medium text-muted-foreground">
        {t("Product")}
      </Text>
      <Text class="flex-1 min-w-0 text-[13px] font-medium text-muted-foreground">
        {t("Location")}
      </Text>
      <Text class="w-[176px] pr-[120px] text-right text-[13px] font-medium text-muted-foreground">
        {t("Amount")}
      </Text>
      <Text class="w-[112px] text-[13px] font-medium text-muted-foreground">
        {t("Best before")}
      </Text>
      <View class="w-[112px]" />
    </View>
    <View class="w-[68px]" />
  </View>
);

const group = (title: string, count: number) => (
  <View class="flex-row items-center gap-2 pt-5 pb-2 md:pl-3 border-b border-border">
    <Text role="header" class="text-[13px] font-medium text-foreground">
      {t(title)}
    </Text>
    <Text class="text-[13px] text-muted-foreground tabular-nums">{String(count)}</Text>
  </View>
);

export function Stock(p: { api: Api }) {
  const state = remote(async (s) => {
    const [overview, products, locations, units] = await Promise.all([
      p.api.v2(routes.stockOverview, { signal: s }),
      getRows(p.api, routes.products, s),
      getRows(p.api, routes.locations, s),
      getRows(p.api, routes.units, s),
    ]);
    return { overview, products, locations, units };
  });
  const groups = remote((s) => getRows(p.api, routes.productGroups, s));
  const proposals = remote((s) => nutritionProposals(p.api, s));
  onWrite(() => void proposals.refresh());
  const volatile = remote((s) => stockVolatile(p.api, s));
  const refreshAll = async () => {
    await Promise.all([state.refresh(), volatile.refresh()]);
  };
  const query = signal(""),
    filter = signal("all"),
    filterLocation = signal(""),
    filterGroup = signal(""),
    sort = signal("urgency"),
    filtering = signal(false),
    scanner = signal(false),
    review = signal(false);
  const undo = signal(""),
    notice = signal(""),
    op = operations(refreshAll);
  const contents = signal(false);
  const locationName = (id: unknown) =>
    state.data()?.locations.find((l) => Number(l.id) === Number(id))?.name ?? t("Unknown location");
  /** Every product joined with its stock row, by name. */
  const allRows = (): Row[] => {
    const data = state.data();
    if (!data) return [];
    const list = volatile.data();
    return data.products
      .map((item) => {
        const stock = data.overview.rows.find((r: Row) => Number(r.product_id) === Number(item.id));
        return {
          ...item,
          product_id: item.id,
          product_name: item.name,
          amount: 0,
          stockUnit: findUnit(data.units, item.qu_id_stock),
          ...stock,
          volatile: list
            ? {
                due: list.due.has(Number(item.id)),
                overdue: list.overdue.has(Number(item.id)),
                expired: list.expired.has(Number(item.id)),
                missing: list.missing.has(Number(item.id)),
              }
            : undefined,
          locationLabel:
            stock?.location_names?.filter(Boolean).join(", ") ||
            data.locations.find((l) => Number(l.id) === Number(item.location_id))?.name ||
            "",
        };
      })
      .toSorted(byName);
  };
  /** Products matching the search, location and group; the status comes after. */
  const rows = (): Row[] =>
    allRows().filter((r) => {
      if (!String(r.product_name).toLowerCase().includes(query().toLowerCase())) return false;
      if (filterGroup() && String(r.product_group_id ?? "") !== filterGroup()) return false;
      if (filterLocation()) {
        const name = locationName(filterLocation());
        const matches = r.location_names?.length
          ? r.location_names.includes(name)
          : String(r.location_id) === filterLocation();
        if (!matches) return false;
      }
      return true;
    });
  const narrowed = () => Boolean(filterLocation() || filterGroup());
  const status = (value: string) => statuses.find((s) => s.value === value) ?? statuses[0];
  const countOf = (value: string) => rows().filter(status(value).test).length;
  /**
   * The chosen status. An urgent segment that empties by itself (the last due
   * item used up) falls back to All; one chosen alongside a location or group
   * stays, so the empty result can say the filters exclude everything.
   */
  const view = () => {
    const f = filter();
    if (!urgent.includes(f) || narrowed()) return status(f).value;
    return countOf(f) > 0 ? f : "all";
  };
  const segments = () =>
    statuses
      .filter(
        (s) =>
          s.value === "all" ||
          s.value === view() ||
          (urgent.includes(s.value) && countOf(s.value) > 0),
      )
      .map((s) => ({ value: s.value, label: s.short ?? s.title, count: countOf(s.value) }));
  const order = (a: Row, b: Row) =>
    sort() === "name"
      ? byName(a, b)
      : sort() === "quantity"
        ? Number(a.amount) - Number(b.amount) || byName(a, b)
        : urgency(a, b);
  const shown = (): Row[] => rows().filter(status(view()).test).toSorted(order);
  /** Urgency order on All splits the list into "Needs attention" and the rest. */
  const grouped = () => view() === "all" && sort() === "urgency";
  const attentionRows = () => shown().filter(attention);
  const restRows = () => shown().filter((r) => !attention(r));
  const rulerItems = (): RulerItem[] =>
    allRows()
      .filter((r) => daysLeft(r) != null)
      .map((r) => ({
        id: String(r.product_id),
        name: String(r.product_name),
        days: daysLeft(r)!,
        row: r,
      }));
  /** Location, group and a non-default sort: what "Filter and sort" holds beyond the segments. */
  const extraFilters = () =>
    (filterLocation() ? 1 : 0) + (filterGroup() ? 1 : 0) + (sort() !== "urgency" ? 1 : 0);
  const showAll = () => {
    filter.set("all");
    filterLocation.set("");
    filterGroup.set("");
    query.set("");
  };
  const sheet = productSheet({
    api: p.api,
    op,
    data: state.data,
    stockRow: (id) => allRows().find((r) => String(r.product_id) === id),
    locationName,
    refresh: state.refresh,
    refreshAll,
    notice,
    undo,
  });
  const barcode = barcodeEntry({
    api: p.api,
    op,
    products: () => state.data()?.products ?? [],
    refresh: state.refresh,
    onProduct: sheet.start,
    onReview: sheet.review,
    onAdded: (id) => sheet.details({ product_id: id }),
  });
  async function quick(r: Row) {
    const count = consumeAmount(r);
    let transaction = "";
    const ok = await op.run(async () => {
      transaction = await bookStock(p.api, r.product_id, "consume", count);
    }, "");
    if (ok) {
      undo.set(transaction);
      notice.set(
        t("Used %s %s of %s.", figure(count), unitName(r.stockUnit, count), r.product_name),
      );
    }
  }

  const row = (r: Row) => {
    const d = daysLeft(r);
    const use = consumeAmount(r);
    return (
      <View class="flex-row items-center gap-3 md:gap-2 border-b border-border min-h-16 md:min-h-[52px] hover:bg-card">
        <Button
          accessibilityLabel={t("View %s", r.product_name)}
          onPress={() => sheet.details(r)}
          class={`flex-1 min-w-0 self-stretch flex-row items-center gap-3 md:gap-4 md:pl-3 py-2 rounded-md ${focusRing}`}
        >
          <View class="flex-1 md:flex-[2] min-w-0 gap-0.5">
            <Text style={{ numberOfLines: 2 }} class="text-[15px] font-medium text-foreground">
              {r.product_name}
            </Text>
            <View class="flex-row flex-wrap items-baseline md:hidden">
              <Text class="text-[13px] text-muted-foreground">{r.locationLabel}</Text>
              {phoneDue(r) ? (
                <Text class={`text-[13px] tabular-nums ${dueTone(d, dueSoon("stock"))}`}>
                  {`${r.locationLabel ? " · " : ""}${phoneDue(r)}`}
                </Text>
              ) : null}
            </View>
          </View>
          <View class="hidden md:flex flex-1 min-w-0">
            <Text style={{ numberOfLines: 1 }} class="text-[13px] text-muted-foreground">
              {r.locationLabel}
            </Text>
          </View>
          <View class="shrink-0 md:w-[176px] items-end gap-1 md:pr-6">
            {inStock(r) ? (
              <View>
                {/* Phone: one quantity, read as written ("2 packs"). */}
                <Text class="md:hidden text-[15px] tabular-nums font-medium text-foreground">
                  {figure(r.amount)}
                  <Text class="font-normal text-muted-foreground">
                    {r.unit_label ? ` ${r.unit_label}` : ""}
                  </Text>
                </Text>
                {/* Desktop: figure in a fixed right-aligned slot, unit after it, so numerals form a true column. */}
                <View class="hidden md:flex flex-row items-baseline gap-1.5">
                  <Text class="w-14 text-right text-[15px] tabular-nums font-medium text-foreground">
                    {figure(r.amount)}
                  </Text>
                  <Text
                    style={{ numberOfLines: 1 }}
                    class="w-[90px] text-[15px] text-muted-foreground"
                  >
                    {r.unit_label ?? ""}
                  </Text>
                </View>
              </View>
            ) : (
              <Text class="text-[15px] text-muted-foreground">{t("Not in stock")}</Text>
            )}
            {belowMin(r) ? <MinNote r={r} /> : null}
          </View>
          <View class="hidden md:flex w-[112px]">
            <Text
              class={`text-sm tabular-nums ${d != null && d < 0 ? "text-destructive" : bestBefore(r)?.kind === "date" ? "text-ink-soft" : "text-muted-foreground"}`}
            >
              {bestBefore(r)?.text ?? ""}
            </Text>
          </View>
          <View class="hidden md:flex w-[112px]">
            <Text
              class={`text-[13px] tabular-nums ${dueTone(d, dueSoon("stock"))} ${urgentDate(d) ? "font-medium" : ""}`}
            >
              {d == null ? "" : relativeDays(d)}
            </Text>
          </View>
        </Button>
        <View class="w-16 md:w-[68px] shrink-0 items-end md:pr-1">
          {Number(r.amount) >= use && !Number(r.enable_tare_weight_handling) ? (
            <Button
              accessibilityLabel={t("Use %s %s", use, r.product_name)}
              disabled={op.busy()}
              onPress={() => void quick(r)}
              class={`shrink-0 min-h-11 md:min-h-8 min-w-[52px] px-2.5 rounded-lg border border-input bg-card items-center justify-center hover:border-foreground active:bg-accent ${focusRing} disabled:opacity-40`}
            >
              <Text
                style={{ numberOfLines: 1 }}
                class="text-[13px] font-medium text-foreground tabular-nums"
              >
                {t("Use %s", use)}
              </Text>
            </Button>
          ) : null}
        </View>
      </View>
    );
  };
  const purchaseAction = () => (
    <Action label="Add purchase" icon="plus" primary onPress={() => sheet.purchase()} />
  );
  /** Opens the barcode strip; an icon on phones, icon and word on desktop. */
  const scanToggle = () => (
    <Button
      accessibilityLabel={scanner() ? t("Hide barcode entry") : t("Barcode entry")}
      selected={scanner()}
      onPress={() => {
        scanner.set(!scanner());
        barcode.clearError();
      }}
      class={`min-h-11 min-w-11 md:min-h-9 md:min-w-0 md:px-2.5 flex-row gap-1.5 items-center justify-center rounded-lg border ${scanner() ? "border-foreground bg-selected" : "border-transparent hover:bg-accent"} ${focusRing}`}
    >
      <Icon name="scan" size={16} tint="foreground" />
      <Text class="hidden md:flex text-sm font-medium text-foreground">{t("Barcode")}</Text>
    </Button>
  );
  const searchField = () => (
    <Search
      label="Search products"
      placeholder="Search products"
      value={query()}
      onChange={(v) => query.set(v)}
    />
  );
  const count = () => state.data()?.products.length ?? 0;
  const narrowedLabel = () =>
    [
      filterLocation() ? locationName(filterLocation()) : "",
      filterGroup() ? (groups.data()?.find((g) => String(g.id) === filterGroup())?.name ?? "") : "",
    ]
      .filter(Boolean)
      .join(" · ");

  return (
    <View class="gap-5 md:gap-6">
      <View class="gap-3">
        <View class="flex-row items-center gap-2 md:gap-3 min-h-11">
          <View class="flex-1 min-w-0">
            <Heading
              title="Stock"
              detail={count() ? tn("%s product", "%s products", count(), count()) : undefined}
            />
          </View>
          {wide() && count() ? searchField() : null}
          {scanToggle()}
          {purchaseAction()}
        </View>
        {!wide() && count() ? <View class="flex-row">{searchField()}</View> : null}
      </View>
      {scanner() ? barcode.view() : null}
      {proposals.data()?.length ? (
        <View class="flex-row items-center gap-2.5 min-h-11 px-3 rounded-lg border border-border bg-card">
          <Icon name="inbox" size={15} />
          <Count value={proposals.data()!.length} />
          <Text style={{ numberOfLines: 1 }} class="flex-1 min-w-0 text-sm text-ink-soft">
            {tn(
              "Nutrition change to review",
              "Nutrition changes to review",
              proposals.data()!.length,
            )}
          </Text>
          <Button
            accessibilityLabel={t("Review %s nutrition changes", proposals.data()!.length)}
            onPress={() => review.set(true)}
            class={`min-h-11 md:min-h-8 px-1 justify-center rounded-md ${focusRing}`}
          >
            <Text class="text-sm font-medium text-foreground underline decoration-input underline-offset-4 hover:decoration-foreground">
              {t("Review")}
            </Text>
          </Button>
        </View>
      ) : null}
      {rulerItems().length ? (
        <View>
          <View class="hidden md:flex md:flex-col">
            <Ruler items={rulerItems()} span={30} onSelect={sheet.details} />
          </View>
          <View class="md:hidden">
            <Ruler items={rulerItems()} span={14} compact onSelect={sheet.details} />
          </View>
        </View>
      ) : null}
      <LoadState of={state} />
      <Feedback error={op.error()} success={op.success()} />
      {notice() ? (
        <View class="flex-row flex-wrap items-center gap-x-3 gap-y-1 rounded-lg bg-secondary pl-3 pr-1.5 min-h-11 py-1">
          <Icon name="check" size={15} tint="foreground" />
          <View class="flex-1 min-w-0">
            <Text class="text-sm text-foreground">{notice()}</Text>
          </View>
          {undo() ? (
            <Action
              label="Undo stock change"
              icon="undo"
              quiet
              compact
              disabled={op.busy()}
              onPress={() =>
                void op.run(async () => {
                  await p.api.request(undoTransaction(undo()), "POST");
                  if (op.alive()) {
                    undo.set("");
                    notice.set("");
                  }
                }, "Stock change undone.")
              }
            />
          ) : null}
        </View>
      ) : null}
      {state.loaded() && !count() ? (
        <Empty title="No products yet" detail="Your stock starts with your first purchase." />
      ) : null}
      {count() ? (
        <View class="gap-3">
          <View class="gap-2">
            <View class="flex-row items-center gap-3">
              <View class="flex-1 min-w-0">
                <Segments
                  label="Filter products"
                  items={segments()}
                  fixed
                  value={view()}
                  onChange={(v) => filter.set(v)}
                />
              </View>
              {grouped() && attentionRows().length ? (
                <Text class="hidden md:flex text-[13px] text-muted-foreground">
                  {t("Sorted by urgency")}
                </Text>
              ) : null}
              <Button
                accessibilityLabel="Filter and sort"
                onPress={() => filtering.set(true)}
                class={`shrink-0 min-h-11 md:min-h-8 px-2.5 flex-row gap-1.5 items-center rounded-lg hover:bg-accent active:bg-accent ${focusRing}`}
              >
                <Text class="text-sm font-medium text-foreground">
                  {wide() ? t("Filter and sort") : t("Filter")}
                </Text>
                {extraFilters() ? <Count value={extraFilters()} /> : null}
              </Button>
            </View>
            {narrowed() || sort() !== "urgency" ? (
              <View class="flex-row flex-wrap items-center gap-x-2 min-h-8">
                <Text style={{ numberOfLines: 1 }} class="shrink min-w-0 text-[13px] text-ink-soft">
                  {[narrowedLabel(), sort() !== "urgency" ? `by ${sortTitle(sort())}` : ""]
                    .filter(Boolean)
                    .join(" · ")}
                </Text>
                <Button
                  accessibilityLabel="Clear filters"
                  onPress={() => {
                    filterLocation.set("");
                    filterGroup.set("");
                    sort.set("urgency");
                  }}
                  class={`min-h-11 md:min-h-8 px-1 justify-center rounded-md ${focusRing}`}
                >
                  <Text class="text-[13px] font-medium text-foreground underline decoration-input underline-offset-4 hover:decoration-foreground">
                    {t("Clear")}
                  </Text>
                </Button>
              </View>
            ) : null}
          </View>
          {!state.loading() && shown().length === 0 ? (
            query() && !narrowed() && view() === "all" ? (
              <Empty
                title={["No products match “%s”", query()]}
                detail="Check the spelling, or create it as a new product with a purchase."
              >
                <View class="pt-2">
                  <Action
                    label={["Create %s", query()]}
                    icon="plus"
                    onPress={() => sheet.create(query())}
                  />
                </View>
              </Empty>
            ) : (
              <Empty
                title={
                  query()
                    ? ["No products match “%s” with these filters.", query()]
                    : "No products match these filters."
                }
                detail="Try another status or location, or show every product again."
              >
                <View class="flex-row flex-wrap justify-center gap-2 pt-2">
                  <Action
                    label="Show all products"
                    onPress={() => {
                      showAll();
                      filtering.set(false);
                    }}
                  />
                  {query().trim() ? (
                    <Action
                      label={["Create %s", query()]}
                      icon="plus"
                      quiet
                      onPress={() => sheet.create(query())}
                    />
                  ) : null}
                </View>
              </Empty>
            )
          ) : null}
          {shown().length ? (
            <View>
              {columns()}
              {grouped() ? (
                <View>
                  {attentionRows().length ? group("Needs attention", attentionRows().length) : null}
                  <Each of={attentionRows()}>{(r) => row(r())}</Each>
                  {attentionRows().length && restRows().length
                    ? group("Everything else", restRows().length)
                    : null}
                  <Each of={restRows()}>{(r) => row(r())}</Each>
                </View>
              ) : (
                <View>
                  <Each of={shown()}>{(r) => row(r())}</Each>
                </View>
              )}
            </View>
          ) : null}
        </View>
      ) : null}
      <Panel
        open={filtering()}
        title="Filter and sort"
        onClose={() => filtering.set(false)}
        footer={
          <View class="flex-row flex-wrap items-center justify-between gap-2">
            <Action
              label="Reset filters"
              quiet
              onPress={() => {
                showAll();
                sort.set("urgency");
              }}
            />
            <Action
              label="Refresh stock"
              quiet
              disabled={state.loading() || op.busy()}
              onPress={() => {
                void state.refresh();
                void groups.refresh();
              }}
            />
          </View>
        }
      >
        <View class="gap-4">
          <Choice
            label="Stock status"
            value={view()}
            items={statuses.map((s) => ({ value: s.value, title: s.title, fixed: true }))}
            onChange={(v) => filter.set(v || "all")}
          />
          <Choice
            label="Stock location"
            value={filterLocation()}
            items={[
              { value: "", title: "All locations", fixed: true },
              ...(state.data()?.locations ?? []).map((r) => ({
                value: String(r.id),
                title: r.name,
              })),
            ]}
            onChange={(v) => filterLocation.set(v)}
          />
          {filterLocation() ? (
            <View class="-mt-2 items-start -ml-3">
              <Action
                label={["Show what is in %s", locationName(filterLocation())]}
                icon="package"
                quiet
                onPress={() => {
                  filtering.set(false);
                  contents.set(true);
                }}
              />
            </View>
          ) : null}
          <LoadState of={groups} />
          {groups.data()?.length ? (
            <Choice
              label="Product group"
              value={filterGroup()}
              items={[
                { value: "", title: "All groups", fixed: true },
                ...(groups.data() ?? []).map((r) => ({ value: String(r.id), title: r.name })),
              ]}
              onChange={(v) => filterGroup.set(v)}
            />
          ) : null}
          <Choice
            label="Sort products"
            value={sort()}
            items={sorts}
            fixed
            onChange={(v) => sort.set(v || "urgency")}
          />
          <Note>
            {tn(
              "%s of %s product shown. Urgency puts what needs attention first.",
              "%s of %s products shown. Urgency puts what needs attention first.",
              count(),
              shown().length,
              count(),
            )}
          </Note>
        </View>
      </Panel>
      {sheet.view()}
      <LocationContents
        api={p.api}
        open={contents()}
        locationId={filterLocation()}
        locationName={filterLocation() ? locationName(filterLocation()) : ""}
        products={state.data()?.products ?? []}
        units={state.data()?.units ?? []}
        onClose={() => contents.set(false)}
      />
      <Panel
        open={review()}
        title="Nutrition changes"
        onClose={() => {
          review.set(false);
          void proposals.refresh();
        }}
      >
        <Nutrition api={p.api} />
      </Panel>
    </View>
  );
}
