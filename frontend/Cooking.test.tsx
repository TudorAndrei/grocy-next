import { expect, open, test } from "nsh/test";
import { network, server } from "./test-fixtures";

const recipes = [
  { id: 1, name: "Soup", desired_servings: 2, missing_products_count: 0 },
  { id: 2, name: "Stew", desired_servings: 4, missing_products_count: 0 },
  { id: 3, name: "Pie", desired_servings: 4, missing_products_count: 0 },
];
const fulfillment = [
  {
    recipe_id: 1,
    need_fulfilled: 1,
    need_fulfilled_with_shopping_list: 1,
    missing_products_count: 0,
  },
  {
    recipe_id: 2,
    need_fulfilled: 0,
    need_fulfilled_with_shopping_list: 0,
    missing_products_count: 2,
  },
  {
    recipe_id: 3,
    need_fulfilled: 0,
    need_fulfilled_with_shopping_list: 1,
    missing_products_count: 1,
  },
];
const view = {
  recipe_id: 1,
  cards: [{ name: "Soup", desired_servings: 2, ingredients: [], preparation_html: "" }],
};

async function openMeals(extra: Record<string, any>) {
  const app = await open("./App.tsx", {
    network: {
      ...network,
      [`GET ${server}/api/v2/recipes/overview`]: { body: recipes },
      [`GET ${server}/api/recipes/fulfillment`]: { body: fulfillment },
      [`GET ${server}/api/v2/meal-plan/calendar*`]: {
        body: {
          events: [],
          recipes: [],
          units: [],
          sections: [
            { id: -1, name: "", sort_number: 0 },
            { id: 4, name: "Dinner", sort_number: 2 },
          ],
        },
      },
      [`GET ${server}/api/v2/recipes/1/view`]: { body: view },
      ...extra,
    },
  });
  await app.press("Use development API key");
  await app.press("Connect");
  await app.waitFor("Oats");
  await app.press("Meals");
  return app;
}

test("recipes show what stock covers, from the fulfillment report", async () => {
  const app = await openMeals({});
  await app.press("Recipes");
  await app.waitFor("Enough in stock");
  expect(app.texts()).toContain("2 missing");
  expect(app.texts()).toContain("1 missing · on list");
});

test("a recipe is copied and the copy is listed", async () => {
  const copied: string[] = [];
  const app = await openMeals({
    [`POST ${server}/api/recipes/1/copy`]: (req: any) => {
      copied.push(req.url.slice(server.length));
      return { body: { created_object_id: 9 } };
    },
  });
  await app.press("Recipes");
  await app.press("Soup");
  await app.press("Copy recipe");
  await app.waitFor("Recipe copied.");
  expect(copied).toEqual(["/api/recipes/1/copy"]);
});

test("a recipe sheet downloads the recipe's Grocycode", async () => {
  const app = await openMeals({});
  await app.press("Recipes");
  await app.press("Soup");
  await app.press("Download Grocycode");
  await app.waitFor("Grocycode opened.");
  expect(app.openedUrls()).toEqual([
    `${server}/api/v2/recipes/1/grocycode?download=true&download_token=test-token`,
  ]);
});

test("a meal is planned into a chosen section", async () => {
  const planned: Record<string, unknown>[] = [];
  const app = await openMeals({
    [`POST ${server}/api/objects/meal_plan`]: (req: any) => {
      planned.push(JSON.parse(req.body ?? "{}"));
      return { body: { created_object_id: "1" } };
    },
  });
  await app.press("Plan a meal");
  await app.press("Recipe");
  await app.press("Soup");
  await app.press("Section");
  await app.press("Dinner");
  await app.press("Add meal");
  await app.waitFor("Meal planned.");
  expect(planned.length).toBe(1);
  expect(planned[0].section_id).toBe(4);
  expect(planned[0].recipe_id).toBe(1);
});
