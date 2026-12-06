import { Text, View } from "nsh";
import { Api, type Row } from "../api";
import type { components } from "../generated/server";
import { remote, operations, LoadState } from "../data";
import { Action, Empty, Icon, Note, Surface, Feedback } from "../ui";
import { t } from "../i18n";
import { nutritionProposals, routes, getRows } from "../queries";
import {
  allergenNames,
  amount,
  basis,
  extraGroups,
  nutrition,
  nutrients,
  present,
  status,
  type Nutrient,
} from "../nutrition";
type Proposal = components["schemas"]["NutritionProposalView"];
type NutritionRecord = components["schemas"]["NutritionRecord"];

const sources: { [type: string]: string } = {
  packaging_label: "Packaging label",
  manual: "Entered by hand",
  external_database: "Food database",
};
const same = (a: unknown, b: unknown) =>
  a == null || b == null || a === "" || b === ""
    ? (a ?? "") === (b ?? "")
    : Number(a) === Number(b);

export function Nutrition(p: { api: Api }) {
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
  const op = operations(state.refresh);
  const product = (id: number) =>
    state.data()?.products.find((i) => Number(i.id) === id)?.name ?? t("Product %s", id);
  return (
    <View class="gap-4 max-w-[720px]">
      <Feedback error={op.error()} success={op.success()} />
      <LoadState of={state} />
      {state.loaded() && !state.data()?.proposals.length ? (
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
