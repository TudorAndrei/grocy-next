import { Text, View } from "nsh";
import type { Api, Row } from "./api";
import { remote, operations, LoadState } from "./data";
import { Action, Note, Subheading, Feedback } from "./ui";
import { t, tn } from "./i18n";

/*
 * Nutrition labels: the nutrients and allergens in label order, how a value and its
 * basis read, and a product's own nutrition with its revisions.
 */

export type Nutrient = [key: string, label: string, unit: string];
/** Nutrients in label order, with the unit each value is measured in. */
export const nutrients: Nutrient[] = [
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
/** An allergen's status in words; a dash when unknown. */
export const status = (value: unknown) =>
  value ? t(allergenStatus[String(value)] ?? String(value)) : "—";
/** The rows of a group that have a value on either side. */
export const present = (rows: Nutrient[], ...sides: Row[]) =>
  rows.filter(([key]) => sides.some((side) => side[key] != null));
/** The extra nutrient groups with the rows that have a value on either side; empty groups are left out. */
export const presentGroups = (...sides: Row[]) =>
  extraGroups
    .map((group) => ({ title: group.title, rows: present(group.rows, ...sides) }))
    .filter((group) => group.rows.length);
/** The allergens with a status on either side. */
export const presentAllergens = (...sides: Row[]) =>
  allergenNames.filter(([key]) => sides.some((side) => side[key] != null));
/** "12 g"; a dash when there is no value. */
export const amount = (value: unknown, unit: string) =>
  value == null || value === "" ? "—" : `${value} ${unit}`;
/** What the values are measured per: "per 100 g", "per 1 serving". */
export const basis = (quantity: string | number, unit: string) =>
  unit === "serving"
    ? t("per %s %s", quantity, tn("serving", "servings", Number(quantity)))
    : t("per %s %s", quantity, unit);
/** A product's nutrition revisions and its current record; no record before the first revision. */
export async function nutrition(api: Api, productId: number, signal: AbortSignal) {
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
  const groups = () => presentGroups(stored());
  const allergens = () => (record()?.allergens ?? {}) as Row;
  const allergenRows = () => presentAllergens(allergens());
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
      ) : state.loaded() ? (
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
                      accessibilityLabel={["Restore %s", r().revision]}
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
