import { Text, View } from "nsh";
import { Api, type Row } from "../api";
import type { components } from "../generated/server";
import { remote, operations, LoadState } from "../data";
import { Action, Empty, Icon, Note, Subheading, Surface, Feedback } from "../ui";
import { t } from "../i18n";
import { nutritionProposals, routes, getRows } from "../queries";
type Proposal = components["schemas"]["NutritionProposalView"];
type NutritionRecord = components["schemas"]["NutritionRecord"];

type Nutrient = [key: string, label: string, unit: string];
/** Nutrients in label order, with the unit each value is measured in. */
const nutrients: Nutrient[] = [
  ["energy_kcal", "Energy", "kcal"],
  ["energy_kj", "Energy", "kJ"],
  ["fat_g", "Fat", "g"],
  ["saturated_fat_g", "Saturated fat", "g"],
  ["carbohydrates_g", "Carbohydrates", "g"],
  ["sugars_g", "Sugars", "g"],
  ["fiber_g", "Fibre", "g"],
  ["protein_g", "Protein", "g"],
  ["salt_g", "Salt", "g"],
];
/** Optional label items, shown only when a value exists. Titles go through t() when drawn. */
const extraGroups: { title: string; rows: Nutrient[] }[] = [
  {
    title: "Fats",
    rows: [
      ["monounsaturated_fat_g", "Monounsaturated fat", "g"],
      ["polyunsaturated_fat_g", "Polyunsaturated fat", "g"],
      ["trans_fat_g", "Trans fat", "g"],
      ["cholesterol_mg", "Cholesterol", "mg"],
    ],
  },
  {
    title: "Carbohydrates",
    rows: [
      ["starch_g", "Starch", "g"],
      ["added_sugars_g", "Added sugars", "g"],
      ["polyols_g", "Polyols", "g"],
    ],
  },
  {
    title: "Vitamins",
    rows: [
      ["vitamin_a_ug", "Vitamin A", "µg"],
      ["vitamin_d_ug", "Vitamin D", "µg"],
      ["vitamin_e_mg", "Vitamin E", "mg"],
      ["vitamin_k_ug", "Vitamin K", "µg"],
      ["vitamin_c_mg", "Vitamin C", "mg"],
      ["thiamin_mg", "Thiamin", "mg"],
      ["riboflavin_mg", "Riboflavin", "mg"],
      ["niacin_mg", "Niacin", "mg"],
      ["vitamin_b6_mg", "Vitamin B6", "mg"],
      ["folate_ug", "Folate", "µg"],
      ["vitamin_b12_ug", "Vitamin B12", "µg"],
      ["biotin_ug", "Biotin", "µg"],
      ["pantothenic_acid_mg", "Pantothenic acid", "mg"],
    ],
  },
  {
    title: "Minerals",
    rows: [
      ["sodium_mg", "Sodium", "mg"],
      ["potassium_mg", "Potassium", "mg"],
      ["chloride_mg", "Chloride", "mg"],
      ["calcium_mg", "Calcium", "mg"],
      ["phosphorus_mg", "Phosphorus", "mg"],
      ["magnesium_mg", "Magnesium", "mg"],
      ["iron_mg", "Iron", "mg"],
      ["zinc_mg", "Zinc", "mg"],
      ["copper_mg", "Copper", "mg"],
      ["manganese_mg", "Manganese", "mg"],
      ["fluoride_mg", "Fluoride", "mg"],
      ["selenium_ug", "Selenium", "µg"],
      ["chromium_ug", "Chromium", "µg"],
      ["molybdenum_ug", "Molybdenum", "µg"],
      ["iodine_ug", "Iodine", "µg"],
    ],
  },
];
/** The EU allergens, in label order. */
const allergenNames: [key: string, label: string][] = [
  ["gluten", "Gluten"],
  ["crustaceans", "Crustaceans"],
  ["eggs", "Eggs"],
  ["fish", "Fish"],
  ["peanuts", "Peanuts"],
  ["soybeans", "Soybeans"],
  ["milk", "Milk"],
  ["nuts", "Tree nuts"],
  ["celery", "Celery"],
  ["mustard", "Mustard"],
  ["sesame", "Sesame"],
  ["sulphites", "Sulphites"],
  ["lupin", "Lupin"],
  ["molluscs", "Molluscs"],
];
const allergenStatus: { [status: string]: string } = {
  contains: "Contains",
  may_contain: "May contain",
  free: "Free of",
};
const status = (value: unknown) =>
  value ? t(allergenStatus[String(value)] ?? String(value)) : "—";
/** The rows of a group that have a value on either side. */
const present = (rows: Nutrient[], ...sides: Row[]) =>
  rows.filter(([key]) => sides.some((side) => side[key] != null));
const sources: { [type: string]: string } = {
  packaging_label: "Packaging label",
  manual: "Entered by hand",
  external_database: "Food database",
};
const amount = (value: unknown, unit: string) =>
  value == null || value === "" ? "—" : `${value} ${unit}`;
const basis = (quantity: string | number, unit: string) =>
  unit === "serving"
    ? t("per %s %s", quantity, Number(quantity) === 1 ? "serving" : "servings")
    : t("per %s %s", quantity, unit);
const same = (a: unknown, b: unknown) =>
  a == null || b == null || a === "" || b === ""
    ? (a ?? "") === (b ?? "")
    : Number(a) === Number(b);

/** A product's nutrition revisions and its current record; no record before the first revision. */
async function nutrition(api: Api, productId: number, signal: AbortSignal) {
  const revisions = await api.v2("/api/v2/products/{product_id}/nutrition/revisions", {
    params: { product_id: productId },
    signal,
  });
  const record = revisions.length
    ? await api.v2("/api/v2/products/{product_id}/nutrition", {
        params: { product_id: productId },
        signal,
      })
    : null;
  return { revisions, record };
}

export function Nutrition(p: { api: Api; onReviewed?: () => void }) {
  const state = remote(async (s) => {
    const [proposals, products] = await Promise.all([
      nutritionProposals(p.api, s),
      getRows(p.api, routes.products, s),
    ]);
    const current: Map<number, NutritionRecord | null> = new Map();
    for (const proposal of proposals)
      if (!current.has(proposal.product_id))
        current.set(proposal.product_id, (await nutrition(p.api, proposal.product_id, s)).record);
    return { proposals, products, current };
  });
  const op = operations(async () => {
    await state.refresh();
    p.onReviewed?.();
  });
  const product = (id: number) =>
    state.data()?.products.find((i) => Number(i.id) === id)?.name ?? t("Product %s", id);
  return (
    <View class="gap-4 max-w-[720px]">
      <Feedback error={op.error()} success={op.success()} />
      <LoadState of={state} />
      {!state.loading() && !state.error() && !state.data()?.proposals.length ? (
        <Empty
          plain
          title="Nothing to review"
          detail="When an assistant proposes nutrition for a product, it appears here to compare and approve."
        />
      ) : null}
      <Each of={state.data()?.proposals ?? []}>
        {(r) => (
          <ProposalCard
            proposal={r()}
            product={product(r().product_id)}
            current={state.data()?.current.get(r().product_id) ?? null}
            only={(state.data()?.proposals.length ?? 0) === 1}
            busy={op.busy()}
            onApprove={() =>
              void op.run(
                () =>
                  p.api.v2("/api/v2/nutrition/proposals/{proposal_id}/approve", {
                    method: "post",
                    params: { proposal_id: r().id },
                  }),
                "Nutrition approved.",
              )
            }
            onReject={() =>
              void op.run(
                () =>
                  p.api.v2("/api/v2/nutrition/proposals/{proposal_id}/reject", {
                    method: "post",
                    params: { proposal_id: r().id },
                  }),
                "Proposal rejected.",
              )
            }
          />
        )}
      </Each>
    </View>
  );
}

function CompareRows(p: { rows: Nutrient[]; was: Row; proposed: Row }) {
  return (
    <Each of={p.rows}>
      {(n) => (
        <View class="flex-row items-center gap-3 min-h-10 py-2 border-b border-border">
          <Text
            class={`flex-1 text-sm ${same(p.was[n()[0]], p.proposed[n()[0]]) ? "text-muted-foreground" : "text-foreground"}`}
          >
            {t(n()[1])}
          </Text>
          <Text class="w-24 text-right text-sm tabular-nums text-muted-foreground">
            {amount(p.was[n()[0]], n()[2])}
          </Text>
          <Text
            class={`w-24 text-right text-sm tabular-nums ${same(p.was[n()[0]], p.proposed[n()[0]]) ? "text-muted-foreground" : "font-medium text-foreground"}`}
          >
            {amount(p.proposed[n()[0]], n()[2])}
          </Text>
        </View>
      )}
    </Each>
  );
}

function ProposalCard(p: {
  proposal: Proposal;
  product: string;
  current: NutritionRecord | null;
  only: boolean;
  busy: boolean;
  onApprove: () => void;
  onReject: () => void;
}) {
  const payload = () => p.proposal.payload;
  const proposed = () => payload().nutrients as Row;
  const was = () => (p.current?.nutrients ?? {}) as Row;
  const rows = () => present(nutrients, proposed(), was());
  const groups = () =>
    extraGroups
      .map((group) => ({
        title: group.title,
        rows: present(group.rows, proposed(), was()),
      }))
      .filter((group) => group.rows.length);
  const proposedAllergens = () => (payload().allergens ?? {}) as Row;
  const wasAllergens = () => (p.current?.allergens ?? {}) as Row;
  const allergenRows = () =>
    allergenNames.filter(
      ([key]) => proposedAllergens()[key] != null || wasAllergens()[key] != null,
    );
  const sameBasis = () =>
    !p.current ||
    (p.current.basis_unit === payload().basis.unit &&
      Number(p.current.basis_quantity) === Number(payload().basis.quantity));
  const note = () => payload().source?.note || payload().note || "";
  return (
    <Surface class="p-0">
      <View class="px-4 pt-4 pb-3 md:px-5 gap-1">
        <Text class="text-[15px] font-semibold text-foreground">{p.product}</Text>
        <Text class="text-[13px] text-muted-foreground tabular-nums">
          {[
            t(sources[payload().source?.type ?? ""] ?? payload().source?.type ?? ""),
            payload().origin ? t("from %s", payload().origin) : "",
            basis(payload().basis.quantity, payload().basis.unit),
          ]
            .filter(Boolean)
            .join(" · ")}
        </Text>
        {note() ? <Text class="text-[13px] leading-5 text-ink-soft">{note()}</Text> : null}
      </View>
      <View class="mx-4 md:mx-5">
        <View class="flex-row items-center gap-3 py-2 border-b border-border">
          <Text class="flex-1 text-[13px] text-muted-foreground">{t("Nutrient")}</Text>
          <Text class="w-24 text-right text-[13px] text-muted-foreground">{t("Current")}</Text>
          <Text class="w-24 text-right text-[13px] text-muted-foreground">{t("Proposed")}</Text>
        </View>
        <CompareRows rows={rows()} was={was()} proposed={proposed()} />
        <Each of={groups()}>
          {(g) => (
            <View>
              <Text class="pt-3 pb-1 text-[13px] font-medium text-foreground">{t(g().title)}</Text>
              <CompareRows rows={g().rows} was={was()} proposed={proposed()} />
            </View>
          )}
        </Each>
        {allergenRows().length ? (
          <View>
            <Text class="pt-3 pb-1 text-[13px] font-medium text-foreground">{t("Allergens")}</Text>
            <Each of={allergenRows()}>
              {(a) => (
                <View class="flex-row items-center gap-3 min-h-10 py-2 border-b border-border">
                  <Text
                    class={`flex-1 text-sm ${(wasAllergens()[a()[0]] ?? "") === (proposedAllergens()[a()[0]] ?? "") ? "text-muted-foreground" : "text-foreground"}`}
                  >
                    {t(a()[1])}
                  </Text>
                  <Text class="w-24 text-right text-sm text-muted-foreground">
                    {status(wasAllergens()[a()[0]])}
                  </Text>
                  <Text
                    class={`w-24 text-right text-sm ${(wasAllergens()[a()[0]] ?? "") === (proposedAllergens()[a()[0]] ?? "") ? "text-muted-foreground" : "font-medium text-foreground"}`}
                  >
                    {status(proposedAllergens()[a()[0]])}
                  </Text>
                </View>
              )}
            </Each>
          </View>
        ) : null}
      </View>
      <View class="px-4 md:px-5 py-3 gap-3">
        {!p.current ? (
          <Note>{t("No nutrition is recorded for this product yet.")}</Note>
        ) : !sameBasis() ? (
          <Note>
            {t(
              "Current values are %s; proposed values are %s.",
              basis(p.current.basis_quantity, p.current.basis_unit),
              basis(payload().basis.quantity, payload().basis.unit),
            )}
          </Note>
        ) : null}
        {p.proposal.conflict_reason ? (
          <View class="flex-row items-start gap-2">
            <Icon name="alert" size={15} tint="destructive" />
            <View class="flex-1 min-w-0">
              <Note error>{p.proposal.conflict_reason}</Note>
            </View>
          </View>
        ) : null}
        <View class="flex-row justify-end gap-2">
          <Action label="Reject" quiet disabled={p.busy} onPress={p.onReject} />
          <Action
            label="Approve"
            icon="check"
            primary={p.only}
            disabled={p.busy}
            onPress={p.onApprove}
          />
        </View>
      </View>
    </Surface>
  );
}

function ValueRows(p: { rows: Nutrient[]; values: Row }) {
  return (
    <Each of={p.rows}>
      {(n) => (
        <View class="flex-row items-center justify-between min-h-9 py-1.5 border-b border-border">
          <Text class="text-sm text-muted-foreground">{t(n()[1])}</Text>
          <Text class="text-sm tabular-nums text-foreground">
            {amount(p.values[n()[0]], n()[2])}
          </Text>
        </View>
      )}
    </Each>
  );
}

export function NutritionHistory(p: { api: Api; productId: number }) {
  const state = remote((s) => nutrition(p.api, p.productId, s));
  const op = operations(state.refresh);
  const record = () => state.data()?.record ?? null;
  const stored = () => (record()?.nutrients ?? {}) as Row;
  const values = () => present(nutrients, stored());
  const groups = () =>
    extraGroups
      .map((group) => ({
        title: group.title,
        rows: present(group.rows, stored()),
      }))
      .filter((group) => group.rows.length);
  const allergens = () => (record()?.allergens ?? {}) as Row;
  const allergenRows = () => allergenNames.filter(([key]) => allergens()[key] != null);
  return (
    <View class="gap-3">
      <Subheading
        title="Nutrition"
        detail={record() ? basis(record()!.basis_quantity, record()!.basis_unit) : undefined}
      />
      <LoadState of={state} />
      <Feedback error={op.error()} success={op.success()} />
      {record() ? (
        <View class="border-t border-border">
          <ValueRows rows={values()} values={stored()} />
          <Each of={groups()}>
            {(g) => (
              <View>
                <Text class="pt-3 pb-1 text-[13px] font-medium text-foreground">
                  {t(g().title)}
                </Text>
                <ValueRows rows={g().rows} values={stored()} />
              </View>
            )}
          </Each>
          {allergenRows().length ? (
            <View>
              <Text class="pt-3 pb-1 text-[13px] font-medium text-foreground">
                {t("Allergens")}
              </Text>
              <Each of={allergenRows()}>
                {(a) => (
                  <View class="flex-row items-center justify-between min-h-9 py-1.5 border-b border-border">
                    <Text class="text-sm text-muted-foreground">{t(a()[1])}</Text>
                    <Text class="text-sm text-foreground">{status(allergens()[a()[0]])}</Text>
                  </View>
                )}
              </Each>
            </View>
          ) : null}
        </View>
      ) : !state.loading() && !state.error() ? (
        <Note>{t("No nutrition recorded yet. Approved proposals from Review appear here.")}</Note>
      ) : null}
      {state.data()?.revisions.length ? (
        <View class="gap-1 pt-2">
          <Text class="text-[13px] text-muted-foreground">{t("Revisions")}</Text>
          <View class="border-t border-border">
            <Each of={(state.data()?.revisions ?? []).toSorted((a, b) => b.revision - a.revision)}>
              {(r) => (
                <View class="flex-row items-center gap-3 min-h-11 py-1.5 border-b border-border">
                  <View class="flex-1 min-w-0">
                    <Text class="text-sm tabular-nums text-foreground">
                      {t("Revision %s", r().revision)}
                    </Text>
                    <Text style={{ numberOfLines: 1 }} class="text-[13px] text-muted-foreground">
                      {[r().origin, r().change_summary].filter(Boolean).join(" · ")}
                    </Text>
                  </View>
                  {r().revision === record()?.revision ? (
                    <Text class="px-2.5 text-[13px] text-muted-foreground">{t("Current")}</Text>
                  ) : (
                    <Action
                      label="Restore"
                      accessibilityLabel={t("Restore %s", r().revision)}
                      icon="undo"
                      quiet
                      disabled={op.busy()}
                      onPress={() =>
                        void op.run(
                          () =>
                            p.api.v2(
                              "/api/v2/products/{product_id}/nutrition/revisions/{revision}/restore",
                              {
                                method: "post",
                                params: { product_id: p.productId, revision: r().revision },
                              },
                            ),
                          "Revision restored.",
                        )
                      }
                    />
                  )}
                </View>
              )}
            </Each>
          </View>
        </View>
      ) : null}
    </View>
  );
}
