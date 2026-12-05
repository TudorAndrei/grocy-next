import { signal, Text, View } from "nsh";
import { Api, type Row } from "../api";
import { remote, operations, Feedback, LoadState } from "../data";
import { Action, Choice, Note, Panel, Subheading, shortDate } from "../ui";
import { formatDate, t } from "../i18n";

/** "2.50"; a missing price stays blank. */
const money = (value: unknown) =>
  value == null || value === "" || !Number.isFinite(Number(value))
    ? "—"
    : (Math.round(Number(value) * 100) / 100).toFixed(2);

const fullDate = (value: string) =>
  formatDate(new Date(value.slice(0, 10) + "T12:00:00"), {
    day: "numeric",
    month: "short",
    year: "numeric",
  });

/** What a product paid in the past: date, price per stock unit and the store. */
export function PriceHistory(p: { api: Api; productId: number; unit: string }) {
  const history = remote((s) =>
    p.api.request<Row[]>(`/api/stock/products/${p.productId}/price-history`, "GET", undefined, s),
  );
  return (
    <View class="gap-1">
      <Subheading
        title="Price history"
        detail={history.data()?.length ? String(history.data()!.length) : undefined}
      />
      <LoadState loading={history.loading()} error={history.error()} retry={history.refresh} />
      {!history.loading() && !history.error() && !history.data()?.length ? (
        <View class="py-3 border-b border-border">
          <Note>{t("No prices recorded yet.")}</Note>
        </View>
      ) : null}
      <View>
        <Each of={history.data() ?? []}>
          {(entry) => (
            <View class="flex-row items-center justify-between gap-3 min-h-11 py-2 border-b border-border">
              <Text class="w-24 text-sm text-ink-soft tabular-nums">
                {entry().date ? fullDate(String(entry().date)) : ""}
              </Text>
              <Text
                style={{ numberOfLines: 1 }}
                class="flex-1 min-w-0 text-[13px] text-muted-foreground"
              >
                {entry().shopping_location?.name ?? ""}
              </Text>
              <Text class="text-sm font-medium text-foreground tabular-nums">
                {`${money(entry().price)}${p.unit ? t(" per %s", p.unit) : ""}`}
              </Text>
            </View>
          )}
        </Each>
      </View>
    </View>
  );
}

/** Folds another product into the open one, after a confirmation that names both. */
export function MergeProduct(p: {
  api: Api;
  keepId: number;
  keepName: string;
  products: Row[];
  onMerged: () => Promise<void>;
}) {
  const choosing = signal(false),
    other = signal(""),
    confirming = signal(false);
  const op = operations(p.onMerged);
  const otherName = () =>
    String(p.products.find((r) => String(r.id) === other())?.name ?? t("this product"));
  return (
    <View class="gap-3">
      {!choosing() ? (
        <Action
          label="Merge another product into this one"
          icon="package"
          quiet
          onPress={() => {
            op.error.set("");
            op.success.set("");
            choosing.set(true);
          }}
        />
      ) : (
        <View class="gap-3 pt-3 border-t border-border">
          <Choice
            label="Product to merge in"
            value={other()}
            items={p.products
              .filter((r) => Number(r.id) !== p.keepId)
              .map((r) => ({ value: String(r.id), title: String(r.name) }))}
            onChange={(v) => {
              other.set(v);
              confirming.set(false);
            }}
          />
          {confirming() ? (
            <View class="gap-3">
              <Text class="text-sm text-foreground">
                {t(
                  "Merge %1$s into %2$s? Its stock, history, barcodes and shopping items move to %2$s, and %1$s is deleted. This cannot be undone.",
                  otherName(),
                  p.keepName,
                )}
              </Text>
              <View class="flex-row flex-wrap gap-2">
                <Action
                  label="Confirm merge"
                  icon="trash"
                  danger
                  disabled={op.busy()}
                  onPress={() =>
                    void op
                      .run(
                        () => p.api.post(`/api/stock/products/${p.keepId}/merge/${other()}`),
                        t("%s merged into %s.", otherName(), p.keepName),
                      )
                      .then((ok) => {
                        if (ok) {
                          choosing.set(false);
                          confirming.set(false);
                          other.set("");
                        }
                      })
                  }
                />
                <Action
                  label="Keep both products"
                  quiet
                  disabled={op.busy()}
                  onPress={() => confirming.set(false)}
                />
              </View>
            </View>
          ) : (
            <View class="flex-row flex-wrap gap-2">
              <Action
                label="Review merge"
                disabled={!other()}
                onPress={() => confirming.set(true)}
              />
              <Action label="Cancel" quiet onPress={() => choosing.set(false)} />
            </View>
          )}
        </View>
      )}
      <Feedback error={op.error()} success={op.success()} />
    </View>
  );
}

/** One product's total in a location. */
type Content = { id: number; name: string; amount: number; unit: string; due: string };

function Contents(p: { api: Api; locationId: string; products: Row[]; units: Row[] }) {
  const state = remote((s) =>
    p.api.request<Row[]>(`/api/stock/locations/${p.locationId}/entries`, "GET", undefined, s),
  );
  /** Entries add up per product; the earliest best-before date leads. */
  const contents = (): Content[] => {
    const byProduct = new Map<number, Content>();
    for (const entry of state.data() ?? []) {
      const id = Number(entry.product_id);
      const product = p.products.find((r) => Number(r.id) === id);
      const found = byProduct.get(id);
      const date = String(entry.best_before_date ?? "").slice(0, 10);
      if (found) {
        found.amount += Number(entry.amount);
        if (date && (!found.due || date < found.due)) found.due = date;
      } else
        byProduct.set(id, {
          id,
          name: String(product?.name ?? t("Unknown product")),
          amount: Number(entry.amount),
          unit: String(
            p.units.find((u) => Number(u.id) === Number(product?.qu_id_stock))?.name ?? "",
          ),
          due: date,
        });
    }
    return [...byProduct.values()].toSorted((a, b) => a.name.localeCompare(b.name));
  };
  return (
    <View class="gap-1">
      <LoadState loading={state.loading()} error={state.error()} retry={state.refresh} />
      {!state.loading() && !state.error() && !state.data()?.length ? (
        <Note>{t("Nothing is stored here.")}</Note>
      ) : null}
      <Each of={contents()}>
        {(item) => (
          <View class="flex-row items-baseline justify-between gap-3 min-h-11 py-2 border-b border-border">
            <Text class="flex-1 min-w-0 text-[15px] font-medium text-foreground">
              {item().name}
            </Text>
            <Text class="text-sm text-foreground tabular-nums">
              {`${Math.round(item().amount * 100) / 100} ${item().unit}`.trim()}
            </Text>
            <Text class="w-20 text-right text-[13px] text-muted-foreground tabular-nums">
              {item().due.slice(0, 4) >= "2888"
                ? t("Never")
                : item().due
                  ? shortDate(item().due)
                  : ""}
            </Text>
          </View>
        )}
      </Each>
    </View>
  );
}

/** A location's stock as a plain list, one line per product. */
export function LocationContents(p: {
  api: Api;
  open: boolean;
  locationId: string;
  locationName: string;
  products: Row[];
  units: Row[];
  onClose: () => void;
}) {
  return (
    <Panel open={p.open} title={`${p.locationName} contents`} onClose={p.onClose}>
      {p.open && p.locationId ? (
        <Each of={[p.locationId]}>
          {(id) => <Contents api={p.api} locationId={id()} products={p.products} units={p.units} />}
        </Each>
      ) : null}
    </Panel>
  );
}
