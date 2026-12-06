import { signal, Text, View } from "nsh";
import type { Api, Row } from "../api";
import type { operations } from "../data";
import { Action, Choice, Field, Note } from "../ui";
import { ScanButton } from "../scanner";
import { t } from "../i18n";
import { message } from "../errors";
import { productByBarcode } from "../queries";
import { batchModes } from "../navigation";

type StockAction = (typeof batchModes)[keyof typeof batchModes];
/** What a found barcode opens: the product, or one of the batch stock actions. */
export type ScanAction = "details" | StockAction;
/** The Stock screen's words for the batch actions. */
const actionTitles: Record<StockAction, string> = {
  add: "Purchase",
  consume: "Use",
  open: "Open",
  inventory: "Count",
};
const scanChoices = [
  { value: "details", title: "View product" },
  ...Object.values(batchModes).map((action) => ({ value: action, title: actionTitles[action] })),
];

/**
 * The Stock screen's barcode strip: a code typed, scanned or read by a connected
 * scanner opens its product or a stock action. A code no product has can be looked
 * up online and reviewed in the purchase form or added at once. The strip keeps its
 * state while it is hidden; `view` draws it.
 */
export function barcodeEntry(p: {
  api: Api;
  op: ReturnType<typeof operations>;
  /** The products the screen holds; a code of another product reloads them first. */
  products: () => Row[];
  refresh: () => Promise<void>;
  onProduct: (action: ScanAction, product: Row, stockAmount: number) => void;
  /** Opens the purchase form filled with an online result and its barcode. */
  onReview: (found: Row, barcode: string) => void;
  onAdded: (productId: string) => void;
}) {
  const barcode = signal(""),
    scanAction = signal<ScanAction>("details"),
    scanBusy = signal(false),
    scanError = signal(""),
    found = signal<Row | null>(null),
    unmatched = signal(""),
    lookingUp = signal(false),
    lookupBarcodeValue = signal("");
  async function lookupBarcode() {
    if (scanBusy() || p.op.busy()) return;
    const code = barcode().trim();
    if (!code) {
      scanError.set(t("Enter a barcode or scan with a connected scanner."));
      return;
    }
    scanBusy.set(true);
    scanError.set("");
    unmatched.set("");
    found.set(null);
    try {
      const result = await productByBarcode(p.api, code);
      if (!p.op.alive()) return;
      const item = result.product;
      if (!item) throw new Error(t("No product was returned for this barcode."));
      if (!p.products().some((r) => Number(r.id) === Number(item.id))) await p.refresh();
      if (!p.op.alive()) return;
      p.onProduct(scanAction(), item, result.stockAmount);
      barcode.set("");
    } catch (error) {
      if (p.op.alive()) {
        unmatched.set(code);
        scanError.set(
          t(
            "Barcode lookup failed: %s Check the code or add the product in Settings.",
            message(error),
          ),
        );
      }
    } finally {
      if (p.op.alive()) scanBusy.set(false);
    }
  }
  /** Asks the server's barcode plugin about a code no product has. Nothing is saved yet. */
  async function lookupOnline() {
    const code = unmatched();
    if (!code || lookingUp() || p.op.busy()) return;
    lookingUp.set(true);
    try {
      const result = await p.api.request<Row | null>(
        `/api/stock/barcodes/external-lookup/${encodeURIComponent(code)}`,
      );
      if (!p.op.alive()) return;
      if (result?.name) {
        scanError.set("");
        found.set(result);
        lookupBarcodeValue.set(code);
      } else
        scanError.set(t("Nothing was found online for this barcode. Create the product by hand."));
    } catch (error) {
      if (p.op.alive())
        scanError.set(
          /no barcode lookup plugin/i.test(message(error))
            ? t(
                "Online lookup is not set up on this server. Ask an administrator to choose a barcode lookup plugin, or create the product by hand.",
              )
            : t("Online lookup failed: %s", message(error)),
        );
    } finally {
      if (p.op.alive()) lookingUp.set(false);
    }
  }
  /** Opens the purchase form with the online result filled in; the person reviews it first. */
  function reviewFound() {
    const result = found();
    if (!result) return;
    p.onReview(result, lookupBarcodeValue());
    found.set(null);
    unmatched.set("");
    barcode.set("");
  }
  /** Saves the online result as a product, with its barcode, right away. */
  async function addFound() {
    const code = lookupBarcodeValue();
    let id = "";
    const ok = await p.op.run(async () => {
      const result = await p.api.request<Row>(
        `/api/stock/barcodes/external-lookup/${encodeURIComponent(code)}?add=true`,
      );
      id = String(result?.id ?? "");
    }, "Product added from the online lookup.");
    if (ok) {
      found.set(null);
      unmatched.set("");
      barcode.set("");
      if (id) p.onAdded(id);
    }
  }
  const view = () => (
    <View class="gap-2 pb-5 border-b border-border">
      <View class="gap-3 md:flex-row md:items-end">
        <View class="md:w-48">
          <Choice
            label="Barcode action"
            value={scanAction()}
            items={scanChoices}
            fixed
            onChange={(v) => scanAction.set(v as ScanAction)}
          />
        </View>
        <View class="flex-1 min-w-0">
          <Field
            label="Barcode"
            value={barcode()}
            autoFocus
            placeholder="Scan or enter barcode"
            onChange={(v) => {
              barcode.set(v);
              if (v.trim() !== unmatched()) {
                unmatched.set("");
                found.set(null);
              }
            }}
            onSubmit={() => void lookupBarcode()}
          />
        </View>
        <ScanButton
          disabled={scanBusy() || p.op.busy()}
          onProblem={(m) => {
            scanError.set(m);
            if (m) {
              unmatched.set("");
              found.set(null);
            }
          }}
          onScan={(code) => {
            barcode.set(code);
            void lookupBarcode();
          }}
        />
        <Action
          label={scanBusy() ? "Looking up barcode…" : "Look up barcode"}
          icon="search"
          disabled={scanBusy() || p.op.busy() || !barcode().trim()}
          onPress={() => void lookupBarcode()}
        />
      </View>
      {found() ? (
        <View class="gap-2">
          <Text class="text-sm text-foreground">
            {t(
              "Found online: %s. Review it before anything is saved, or add it now.",
              found()!.name,
            )}
          </Text>
          <View class="flex-row flex-wrap gap-2">
            <Action label="Review in purchase form" disabled={p.op.busy()} onPress={reviewFound} />
            <Action
              label="Add product now"
              quiet
              disabled={p.op.busy()}
              onPress={() => void addFound()}
            />
          </View>
        </View>
      ) : null}
      {scanError() ? (
        <View class="gap-2 items-start">
          <Note error>{scanError()}</Note>
          {unmatched() && !found() ? (
            <Action
              label={lookingUp() ? "Looking up online…" : "Look up online"}
              icon="search"
              disabled={lookingUp() || p.op.busy()}
              onPress={() => void lookupOnline()}
            />
          ) : null}
        </View>
      ) : found() ? null : (
        <Note>
          {t(
            "Scan with a connected scanner or type the code. You review the product before any stock change.",
          )}
        </Note>
      )}
    </View>
  );
  return { view, clearError: () => scanError.set("") };
}
