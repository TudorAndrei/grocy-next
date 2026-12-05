import { expect, open, test } from "nsh/test";
import { network, server } from "./test-fixtures";

const basis = { quantity: "100", unit: "g" };

test("a proposal comparison shows a changed micronutrient and allergen", async () => {
  const app = await open("./App.tsx", {
    network: {
      ...network,
      [`GET ${server}/api/v2/nutrition/proposals`]: {
        body: [
          {
            id: 9,
            product_id: 1,
            expected_revision: 1,
            barcode: null,
            status: "pending",
            conflict_reason: null,
            created_by: 1,
            payload: {
              product_id: 1,
              basis,
              nutrients: {
                energy_kcal: "370",
                iron_mg: "4.5",
                vitamin_d_ug: "2.5",
              },
              allergens: {
                gluten: "contains",
                milk: "may_contain",
                eggs: "free",
              },
              source: { type: "packaging_label" },
              origin: "mcp",
            },
          },
        ],
      },
      [`GET ${server}/api/v2/products/*/nutrition/revisions`]: {
        body: [{ revision: 1 }],
      },
      [`GET ${server}/api/v2/products/1/nutrition`]: {
        body: {
          product_id: 1,
          revision: 1,
          basis_quantity: "100",
          basis_unit: "g",
          nutrients: { energy_kcal: "370", iron_mg: "3" },
          allergens: { gluten: "contains", milk: "contains" },
        },
      },
    },
  });
  await app.press("Use development API key");
  await app.press("Connect");
  await app.waitFor("Oats");
  await app.press("Review");
  await app.waitFor("Minerals");
  const texts = app.texts();
  expect(texts).toContain("Vitamins");
  expect(texts).toContain("Iron");
  expect(texts).toContain("3 mg");
  expect(texts).toContain("4.5 mg");
  expect(texts).toContain("Vitamin D");
  expect(texts).not.toContain("Zinc");
  expect(texts).not.toContain("Fats");
  expect(texts).toContain("Allergens");
  expect(texts).toContain("Milk");
  expect(texts).toContain("May contain");
  expect(texts).toContain("Free of");
});
