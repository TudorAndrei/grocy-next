import { Text, View, type JSX } from "nsh";
import { Api, type Row } from "../api";
import { remote, LoadState } from "../data";
import { dueSoon } from "../settings";
import { Action, Heading, Note, Subheading, dueDays } from "../ui";
import { t } from "../i18n";

/** A large tabular figure over a short muted label; tone only when the figure means trouble. */
function Figure(p: { value: number; label: string; tone?: "destructive" | "due" }) {
  return (
    <View class="gap-0.5 min-w-[96px]">
      <Text
        class={`text-[28px] leading-9 font-semibold tracking-tight tabular-nums ${p.value && p.tone === "destructive" ? "text-destructive" : p.value && p.tone === "due" ? "text-due" : "text-foreground"}`}
      >
        {String(p.value)}
      </Text>
      <Text class="text-[13px] text-muted-foreground">{p.label}</Text>
    </View>
  );
}

/** A hairline section: title and summary on the left, its way in on the right. */
function Section(p: {
  title: string;
  detail?: string;
  action: JSX.Element;
  children?: JSX.Element;
}) {
  return (
    <View class="py-5 border-b border-border gap-4">
      <View class="flex-row items-center justify-between gap-3 min-h-11">
        <Subheading title={p.title} detail={p.detail} />
        {p.action}
      </View>
      {p.children}
    </View>
  );
}

export function Overview(p: {
  api: Api;
  navigate: (page: string) => void;
  batch: (mode: string) => void;
}) {
  const state = remote(async (s) => {
    const [stock, lists, recipes, volatile] = await Promise.all([
      p.api.request<Row>("/api/v2/stock/overview", "GET", undefined, s),
      p.api.request<Row[]>("/api/v2/shopping-lists", "GET", undefined, s),
      p.api.request<Row[]>("/api/objects/recipes", "GET", undefined, s),
      // The server's lists decide the counts; without them the dates on screen do.
      p.api
        .request<Row>(`/api/stock/volatile?due_soon_days=${dueSoon("stock")}`, "GET", undefined, s)
        .catch((e) => {
          if (s?.aborted) throw e;
          return null;
        }),
    ]);
    return { rows: stock.rows as Row[], lists, recipes, volatile };
  });
  const inStock = () => (state.data()?.rows ?? []).filter((r) => Number(r.amount) > 0);
  /** Distinct products on one of the server's volatile lists; null when the server gave none. */
  const listed = (key: string, field = "product_id"): number | null => {
    const list = state.data()?.volatile?.[key];
    return Array.isArray(list) ? new Set((list as Row[]).map((r) => r[field])).size : null;
  };
  const serverCounts = () => listed("due_products") != null;
  const overdue = () =>
    listed("overdue_products") ??
    inStock().filter((r) => (dueDays(r.best_before_date) ?? 99) < 0).length;
  const due = () =>
    listed("due_products") ??
    inStock().filter((r) => {
      const days = dueDays(r.best_before_date) ?? 99;
      return days >= 0 && days <= dueSoon("stock");
    }).length;
  return (
    <View class="gap-5">
      <View class="gap-1">
        <View class="flex-row items-center min-h-11">
          <Heading
            title="Your household"
            detail={state.data() ? t("%s products in stock", inStock().length) : undefined}
          />
        </View>
        <Note>{t("A quick look at your groceries and what needs doing.")}</Note>
      </View>
      <LoadState loading={state.loading()} error={state.error()} retry={state.refresh} />
      {state.data() ? (
        <View class="border-t border-border">
          <Section
            title="Stock"
            action={<Action label="Stock overview" quiet onPress={() => p.navigate("Stock")} />}
          >
            <View class="flex-row flex-wrap gap-x-10 gap-y-4">
              <Figure value={overdue()} label="overdue" tone="destructive" />
              {serverCounts() ? (
                <Figure
                  value={listed("expired_products") ?? 0}
                  label="expired"
                  tone="destructive"
                />
              ) : null}
              <Figure
                value={due()}
                label={
                  dueSoon("stock") === 0
                    ? "due today"
                    : t(
                        "due within %s %s",
                        dueSoon("stock"),
                        dueSoon("stock") === 1 ? "day" : "days",
                      )
                }
                tone="due"
              />
              {serverCounts() ? (
                <Figure
                  value={listed("missing_products", "id") ?? 0}
                  label="below minimum"
                  tone="due"
                />
              ) : null}
            </View>
            <View class="flex-row flex-wrap gap-2">
              <Action label="Purchase" icon="plus" primary onPress={() => p.batch("Purchase")} />
              <Action label="Consume" onPress={() => p.batch("Consume")} />
              <Action label="Open stock" onPress={() => p.batch("Open")} />
              <Action label="Inventory" onPress={() => p.batch("Inventory")} />
            </View>
          </Section>
          <Section
            title="Shopping lists"
            action={
              <Action label="Open shopping lists" quiet onPress={() => p.navigate("Shopping")} />
            }
          >
            <Note>
              {t(
                "%s %s for your next trip. Open a list to add items or start in-store mode.",
                state.data()!.lists.length,
                state.data()!.lists.length === 1 ? "list" : "lists",
              )}
            </Note>
          </Section>
          <Section
            title="Recipes and meals"
            action={<Action label="Plan meals" quiet onPress={() => p.navigate("Meals")} />}
          >
            <Note>
              {t(
                "%s recipes. Plan your week, check ingredients, and cook from stock.",
                state.data()!.recipes.length,
              )}
            </Note>
          </Section>
          <Section
            title="Household routines"
            action={<Action label="View chores" quiet onPress={() => p.navigate("Chores")} />}
          >
            <Note>{t("Keep up with tasks, recurring chores, and batteries.")}</Note>
          </Section>
          <Section
            title="Journal and reports"
            action={<Action label="Open journal" quiet onPress={() => p.navigate("Journal")} />}
          >
            <Note>{t("See past bookings, undo mistakes, and check what you spent.")}</Note>
          </Section>
        </View>
      ) : null}
    </View>
  );
}
