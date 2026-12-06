import { signal, Text, View } from "nsh";
import { Button } from "nsh/base";
import type { Api, Row } from "../api";
import { consumeAmount } from "../settings";
import { remote, LoadState, type operations } from "../data";
import { RichText } from "../rich";
import {
  Action,
  Choice,
  DateField,
  Due,
  Field,
  Note,
  Panel,
  Subheading,
  Toggle,
  focusRing,
  Feedback,
} from "../ui";
import { NEVER, addDays, dateISO, figure, findUnit, positive, quantity, unitName } from "../format";
import { NutritionHistory } from "../nutrition";
import { Grocycode, Picture } from "../files";
import { PrintLabel, printing } from "../printing";
import { MergeProduct, PriceHistory } from "./StockTools";
import { t, tn, raw, type Msg } from "../i18n";
import { belowMin, bookStock, getRows, inStock } from "../queries";
import type { ScanAction } from "./StockBarcode";

/** A booking's message, and the transaction that undoes it ("" when the server gave none). */
export type Booked = { text: string; transaction: string };

/**
 * The Stock screen's product sheet: a product's details, its stock actions (purchase,
 * use, open, count, move), a purchase that creates the product, and the product's
 * own edit form. `view` draws it; the screen opens it with `details`, `purchase`,
 * `create`, `start` and `review`.
 */
export function productSheet(p: {
  api: Api;
  op: ReturnType<typeof operations>;
  data: () => { products: Row[]; locations: Row[]; units: Row[] } | null;
  /** A product's row in the stock list, with its amount. */
  stockRow: (productId: string) => Row | undefined;
  locationName: (locationId: unknown) => string;
  refresh: () => Promise<void>;
  /** Told after each booking; null when a product opens, so an older booking's message goes. */
  onBooked: (booked: Booked | null) => void;
}) {
  const mode = signal(""),
    product = signal(""),
    amount = signal("1"),
    date = signal(""),
    location = signal(""),
    from = signal(""),
    newName = signal(""),
    newUnit = signal(""),
    keepOpen = signal(false),
    editName = signal(""),
    minimum = signal("0"),
    days = signal("0"),
    pendingBarcode = signal("");
  const entries = remote((s) =>
    product() ? getRows(p.api, `/api/stock/products/${product()}/entries`, s) : Promise.resolve([]),
  );
  const labels = printing(p.api);
  const selected = () => p.data()?.products.find((r) => String(r.id) === product());
  const stockUnit = () => findUnit(p.data()?.units, selected()?.qu_id_stock);
  const choose = (id: string) => {
    product.set(id);
    const item = p.data()?.products.find((r) => String(r.id) === id);
    location.set(String(item?.location_id ?? ""));
  };
  function purchase(id = "") {
    pendingBarcode.set("");
    choose(id);
    newName.set("");
    newUnit.set(String(p.data()?.units[0]?.id ?? ""));
    location.set(String(selected()?.location_id ?? p.data()?.locations[0]?.id ?? ""));
    amount.set("1");
    date.set("");
    mode.set("add");
  }
  function details(r: Row) {
    choose(String(r.product_id));
    amount.set("1");
    date.set("");
    mode.set("details");
    p.onBooked(null);
    void entries.refresh();
  }
  async function book() {
    const action = mode();
    let transaction = "";
    const ok = await p.op.run(async () => {
      const count = positive(amount(), action === "inventory");
      let id = product();
      if (!id && action === "add") {
        if (!newName().trim()) throw new Error(t("Choose a product or enter its name."));
        if (!newUnit() || !location())
          throw new Error(t("Choose a unit and a location for this product."));
        const result = await p.api.save("products", {
          name: newName().trim(),
          qu_id_stock: Number(newUnit()),
          qu_id_purchase: Number(newUnit()),
          location_id: Number(location()),
        });
        id = String(result.created_object_id);
        if (!p.op.alive()) return;
        product.set(id);
        if (pendingBarcode()) {
          await p.api.save("product_barcodes", {
            product_id: Number(id),
            barcode: pendingBarcode(),
          });
          pendingBarcode.set("");
        }
        await p.refresh();
      }
      if (!id) throw new Error(t("Choose a product."));
      const body: Row = {};
      if (date()) body.best_before_date = date();
      if (action === "add" && location()) body.location_id = Number(location());
      if (action === "transfer") {
        if (!from() || !location() || from() === location())
          throw new Error(t("Choose different source and destination locations."));
        body.location_id_from = Number(from());
        body.location_id_to = Number(location());
      }
      transaction = await bookStock(p.api, id, action, count, body);
    }, "");
    if (ok) {
      p.onBooked({
        transaction,
        text: action === "add" ? t("Purchase added.") : t("Stock updated."),
      });
      if (action === "add" && keepOpen()) {
        purchase();
      } else mode.set("");
    }
  }
  /** "Quantity (packs)" in the unit the open product is stocked in. */
  const quantityLabel = (): Msg =>
    stockUnit() ? ["Quantity (%s)", unitName(stockUnit())] : "Quantity";
  /** The open product's stock, whatever the list is filtered to. */
  const current = () => p.stockRow(product());
  const currentInStock = () => Boolean(current() && inStock(current()!));
  /** Opens what a scanned barcode asks for: the product, or one of its stock actions. */
  function start(action: ScanAction, item: Row, stockAmount: number) {
    if (action === "add") return purchase(String(item.id));
    details({ product_id: item.id });
    if (action === "details") return;
    amount.set(action === "inventory" ? String(stockAmount) : String(consumeAmount(item)));
    mode.set(action);
  }
  /** The purchase form filled with an online lookup result, which keeps its barcode. */
  function review(found: Row, barcode: string) {
    purchase();
    newName.set(String(found.name));
    if (found.qu_id_stock) newUnit.set(String(found.qu_id_stock));
    if (found.location_id) location.set(String(found.location_id));
    pendingBarcode.set(barcode);
  }
  /** The purchase form for a new product called `name`. */
  function create(name: string) {
    purchase();
    newName.set(name);
  }
  const view = () => (
    <Panel
      open={Boolean(mode())}
      title={
        mode() === "add"
          ? "Add purchase"
          : mode() === "details"
            ? raw(selected()?.name ?? t("Product"))
            : ({
                consume: "Use stock",
                open: "Open stock",
                inventory: "Count stock",
                transfer: "Move stock",
                edit: "Edit product",
              }[mode()] ?? "Product")
      }
      onClose={() => mode.set("")}
      busy={p.op.busy()}
      footer={
        mode() !== "details" ? (
          <View class="gap-2">
            <Feedback error={p.op.error()} success="" />
            <Action
              label={
                mode() === "add"
                  ? "Add to stock"
                  : mode() === "edit"
                    ? "Save product"
                    : "Save stock change"
              }
              primary
              disabled={p.op.busy()}
              onPress={() => {
                if (mode() === "edit")
                  void p.op
                    .run(
                      () =>
                        p.api.save(
                          "products",
                          {
                            name: editName(),
                            min_stock_amount: positive(minimum(), true),
                            default_best_before_days: positive(days(), true),
                            location_id: Number(location()),
                          },
                          Number(product()),
                        ),
                      "Product saved.",
                    )
                    .then((ok) => {
                      if (ok) mode.set("details");
                    });
                else void book();
              }}
            />
          </View>
        ) : null
      }
    >
      {mode() === "details" ? (
        <View class="gap-6">
          <Each of={[product()]}>
            {(id) => (
              <Picture
                api={p.api}
                group="productpictures"
                entity="products"
                id={Number(id())}
                name={selected()?.name ?? t("this product")}
                file={selected()?.picture_file_name}
                onChange={() => void p.refresh()}
              />
            )}
          </Each>
          {selected()?.description ? (
            <RichText html={selected()?.description} label="Product description" />
          ) : null}
          <View class="gap-1">
            <Text class="text-[28px] leading-9 font-semibold tracking-tight tabular-nums text-foreground">
              {quantity(current()?.amount ?? 0, stockUnit())}
            </Text>
            <View class="flex-row flex-wrap items-baseline gap-x-2">
              <Text class="text-sm text-muted-foreground">
                {p.data()?.locations.find((l) => String(l.id) === location())?.name ?? ""}
              </Text>
              {current() && belowMin(current()!) ? (
                <Text class="text-sm text-muted-foreground tabular-nums">
                  {t(
                    "· below minimum of %s %s",
                    figure(current()!.min_stock_amount),
                    unitName(stockUnit(), Number(current()!.min_stock_amount)),
                  ).trim()}
                </Text>
              ) : null}
            </View>
          </View>
          <View class="flex-row flex-wrap gap-2">
            {currentInStock() ? (
              <Action
                label="Use amount"
                onPress={() => {
                  amount.set("1");
                  mode.set("consume");
                }}
              />
            ) : null}
            {currentInStock() && !Number(selected()?.disable_open) ? (
              <Action
                label="Open"
                onPress={() => {
                  amount.set("1");
                  mode.set("open");
                }}
              />
            ) : null}
            <Action
              label="Count"
              onPress={() => {
                amount.set(String(current()?.amount ?? 0));
                mode.set("inventory");
              }}
            />
            {currentInStock() && (p.data()?.locations.length ?? 0) > 1 ? (
              <Action
                label="Move"
                onPress={() => {
                  from.set(String(entries.data()?.[0]?.location_id ?? ""));
                  location.set("");
                  amount.set("1");
                  mode.set("transfer");
                }}
              />
            ) : null}
          </View>
          <View class="gap-1">
            <Subheading
              title="In stock"
              detail={
                entries.data()?.length
                  ? tn("%s entry", "%s entries", entries.data()!.length, entries.data()!.length)
                  : undefined
              }
            />
            <LoadState of={entries} />
            {entries.loaded() && !entries.data()?.length ? (
              <View class="py-3 border-b border-border">
                <Note>{t("Nothing in stock right now.")}</Note>
              </View>
            ) : null}
            <View>
              <Each of={entries.data() ?? []}>
                {(entry) => (
                  <View class="flex-row items-center justify-between gap-3 min-h-11 py-2 border-b border-border">
                    <View class="flex-1 min-w-0 flex-row items-baseline gap-2">
                      <Text class="text-sm font-medium text-foreground tabular-nums">
                        {quantity(entry().amount, stockUnit())}
                      </Text>
                      <Text
                        style={{ numberOfLines: 1 }}
                        class="shrink min-w-0 text-[13px] text-muted-foreground"
                      >
                        {p.locationName(entry().location_id)}
                      </Text>
                    </View>
                    <Due value={entry().best_before_date} />
                    {labels.label() ? (
                      <Action
                        label="Label"
                        accessibilityLabel={raw(
                          t(
                            "Print label for %s %s in %s",
                            figure(entry().amount),
                            unitName(stockUnit(), Number(entry().amount)),
                            p.locationName(entry().location_id),
                          ).replace(/ +/g, " "),
                        )}
                        quiet
                        compact
                        disabled={labels.busy()}
                        onPress={() => void labels.printLabel("entries", entry().id)}
                      />
                    ) : null}
                  </View>
                )}
              </Each>
            </View>
            <Feedback error={labels.error()} success={labels.success()} />
          </View>
          <Each of={[product()]}>
            {(id) => (
              <PriceHistory api={p.api} productId={Number(id())} unit={unitName(stockUnit())} />
            )}
          </Each>
          <View class="gap-2">
            <Action label="Add purchase" icon="plus" primary onPress={() => purchase(product())} />
            <Action
              label="Add to shopping list"
              icon="cart"
              onPress={() =>
                void p.op.run(
                  () =>
                    p.api.request("/api/stock/shoppinglist/add-product", "POST", {
                      product_id: Number(product()),
                      product_amount: 1,
                    }),
                  "Added to the default shopping list.",
                )
              }
            />
            <Feedback error={p.op.error()} success={p.op.success()} />
            <PrintLabel api={p.api} kind="products" id={product()} />
            <Grocycode api={p.api} kind="products" id={product()} />
            <Action
              label="Edit product details"
              icon="pencil"
              quiet
              onPress={() => {
                editName.set(selected()?.name ?? "");
                minimum.set(String(selected()?.min_stock_amount ?? 0));
                days.set(String(selected()?.default_best_before_days ?? 0));
                mode.set("edit");
              }}
            />
            <Each of={[product()]}>
              {(id) => (
                <MergeProduct
                  api={p.api}
                  keepId={Number(id())}
                  keepName={String(selected()?.name ?? t("this product"))}
                  products={p.data()?.products ?? []}
                  onMerged={async () => {
                    await p.refresh();
                    await entries.refresh();
                  }}
                />
              )}
            </Each>
          </View>
          <NutritionHistory api={p.api} productId={Number(product())} />
        </View>
      ) : null}
      {mode() === "add" ? (
        <View class="gap-4">
          <Choice
            label="Product"
            value={product()}
            items={(p.data()?.products ?? []).map((r) => ({
              value: String(r.id),
              title: r.name,
            }))}
            onChange={choose}
          />
          {!product() ? (
            <View class="gap-4">
              <Field
                label="New product name"
                value={newName()}
                onChange={(v) => newName.set(v)}
                placeholder="Or create a product here"
              />
              <Choice
                label="Unit"
                value={newUnit()}
                items={(p.data()?.units ?? []).map((r) => ({
                  value: String(r.id),
                  title: r.name,
                }))}
                onChange={(v) => newUnit.set(v)}
              />
            </View>
          ) : null}
          <Field
            label={quantityLabel()}
            numeric
            value={amount()}
            onChange={(v) => amount.set(v)}
            onSubmit={() => void book()}
          />
          <View class="gap-2">
            <DateField
              label="Best before"
              emptyLabel="Use product default"
              value={date()}
              optional
              onChange={(v) => date.set(v)}
            />
            <View class="flex-row flex-wrap gap-1.5">
              <Each
                of={[
                  ["Default", ""],
                  ["Today", dateISO()],
                  ["+3 days", addDays(dateISO(), 3)],
                  ["+1 week", addDays(dateISO(), 7)],
                  ["Never", NEVER],
                ]}
              >
                {(d) => (
                  <Button
                    selected={date() === d()[1]}
                    onPress={() => date.set(d()[1])}
                    class={`min-h-11 md:min-h-8 px-2 md:px-2.5 rounded-md border items-center justify-center ${date() === d()[1] ? "border-foreground bg-selected" : "border-input bg-card hover:bg-accent"} ${focusRing}`}
                  >
                    <Text
                      class={`text-[13px] tabular-nums ${date() === d()[1] ? "font-medium text-foreground" : "text-ink-soft"}`}
                    >
                      {t(d()[0])}
                    </Text>
                  </Button>
                )}
              </Each>
            </View>
            <Note>
              {date()
                ? date() === NEVER
                  ? t("No due date.")
                  : t("Best-before date selected.")
                : selected()
                  ? t(
                      "Uses the product default: %s days",
                      selected()?.default_best_before_days ?? 0,
                    )
                  : t("Uses the product default.")}
            </Note>
          </View>
          <Toggle
            label="Add another after saving"
            checked={keepOpen()}
            onChange={(v) => keepOpen.set(v)}
          />
        </View>
      ) : null}
      {mode() === "edit" ? (
        <View class="gap-4">
          <Field label="Product name" value={editName()} onChange={(v) => editName.set(v)} />
          <Field label="Minimum stock" numeric value={minimum()} onChange={(v) => minimum.set(v)} />
          <Field
            label="Default best-before days"
            numeric
            value={days()}
            onChange={(v) => days.set(v)}
          />
        </View>
      ) : null}
      {mode() !== "details" && mode() !== "edit" && mode() !== "add" ? (
        <Field
          label={mode() === "inventory" ? "Actually have" : quantityLabel()}
          numeric
          value={amount()}
          onChange={(v) => amount.set(v)}
          onSubmit={() => void book()}
        />
      ) : null}
      {mode() === "transfer" ? (
        <Choice
          label="From location"
          value={from()}
          items={(p.data()?.locations ?? []).map((r) => ({
            value: String(r.id),
            title: r.name,
          }))}
          onChange={(v) => from.set(v)}
        />
      ) : null}
      {["add", "transfer", "edit"].includes(mode()) ? (
        <Choice
          label={mode() === "transfer" ? "To location" : "Location"}
          value={location()}
          items={(p.data()?.locations ?? []).map((r) => ({
            value: String(r.id),
            title: r.name,
          }))}
          onChange={(v) => location.set(v)}
        />
      ) : null}
    </Panel>
  );
  return { details, purchase, create, start, review, view };
}
