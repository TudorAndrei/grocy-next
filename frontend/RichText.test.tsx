import { expect, test } from "nsh/test";
import { network, openSignedIn, server } from "./test-fixtures";

const hostile =
  '<h2>Method</h2><p>Mix <b>well</b> &amp; wait.</p><script>alert("pwned")</script>' +
  '<img src=x onerror="alert(2)"><ol><li>Heat</li><li>Stir</li></ol>' +
  "<ul><li>Salt</li></ul>&lt;b&gt;literal&lt;/b&gt;";

async function openRecipe(preparation: string) {
  const app = await openSignedIn({
    network: {
      ...network,
      [`GET ${server}/api/v2/recipes/overview`]: {
        body: [
          {
            id: 1,
            name: "Soup",
            desired_servings: 2,
            missing_products_count: 0,
          },
        ],
      },
      [`GET ${server}/api/recipes/fulfillment`]: { body: [] },
      [`GET ${server}/api/v2/meal-plan/calendar*`]: {
        body: { events: [], recipes: [], units: [], sections: [] },
      },
      [`GET ${server}/api/v2/recipes/1/view`]: {
        body: {
          recipe_id: 1,
          cards: [
            {
              name: "Soup",
              desired_servings: 2,
              ingredients: [],
              preparation_html: preparation,
            },
          ],
        },
      },
    },
  });
  await app.press("Meals");
  await app.press("Recipes");
  await app.press("Soup");
  return app;
}

test("recipe preparation shows whitelisted tags as native text and drops everything else", async () => {
  const app = await openRecipe(hostile);
  await app.waitFor("Method");
  const texts = app.texts();
  expect(texts).toContain("Mix well & wait.");
  expect(texts).toContain("Heat");
  expect(texts).toContain("1.");
  expect(texts).toContain("2.");
  expect(texts).toContain("•");
  expect(texts).toContain("<b>literal</b>");
  expect(texts.join(" ")).not.toContain("pwned");
  expect(texts.join(" ")).not.toContain("onerror");
  expect(texts.join(" ")).not.toContain("<script");
});

test("plain preparation text still shows", async () => {
  const app = await openRecipe("Simmer for ten minutes.");
  await app.waitFor("Simmer for ten minutes.");
});
