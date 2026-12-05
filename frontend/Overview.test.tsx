import { expect, open, test } from "nsh/test";
import { network, server } from "./test-fixtures";

const overviewRoutes = {
  ...network,
  [`GET ${server}/api/v2/shopping-lists`]: { body: [] },
  [`GET ${server}/api/objects/recipes`]: { body: [] },
};

async function openOverview(extra: Record<string, unknown>) {
  const app = await open("./App.tsx", { network: { ...overviewRoutes, ...extra } });
  await app.press("Use development API key");
  await app.press("Connect");
  await app.waitFor("Oats");
  await app.press("Overview");
  return app;
}

test("overview counts come from the server's volatile lists", async () => {
  const requests: string[] = [];
  const app = await openOverview({
    [`GET ${server}/api/stock/volatile*`]: (req: any) => {
      requests.push(req.url);
      return {
        body: {
          due_products: [{ product_id: 1 }, { product_id: 2 }],
          overdue_products: [{ product_id: 1 }],
          expired_products: [{ product_id: 3 }],
          missing_products: [{ id: 2 }],
        },
      };
    },
  });
  await app.waitFor("due within 5 days");
  expect(app.texts()).toContain("expired");
  expect(app.texts()).toContain("below minimum");
  expect(requests[0]).toContain("due_soon_days=5");
});

test("overview counts fall back to the stock dates when the volatile call fails", async () => {
  const app = await openOverview({
    [`GET ${server}/api/stock/volatile*`]: { status: 500, body: { message: "Broken" } },
  });
  await app.waitFor("due within 5 days");
  expect(app.texts()).toContain("overdue");
  expect(app.texts()).not.toContain("expired");
  expect(app.texts()).not.toContain("below minimum");
});
