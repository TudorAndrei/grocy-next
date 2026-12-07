import { expect, test, type App } from "nsh/test";
import { network, openSignedIn, server } from "./test-fixtures";

/** Oats is past its date, so the dates alone count one overdue product and none due soon. */
const overviewRoutes = {
  ...network,
  [`GET ${server}/api/v2/stock/overview`]: {
    body: {
      rows: [
        {
          product_id: 1,
          product_name: "Oats",
          amount: 3,
          unit_label: "packs",
          location_names: [],
          best_before_date: "2020-01-01",
        },
      ],
    },
  },
  [`GET ${server}/api/v2/shopping-lists`]: { body: [] },
  [`GET ${server}/api/objects/recipes`]: { body: [] },
};

const openOverview = (extra: Record<string, unknown>) =>
  openSignedIn({
    network: { ...overviewRoutes, ...extra },
    screen: "Overview",
  });

/** The figure shown above a count's label. */
const figure = (app: App, label: string) => {
  const texts = app.texts();
  return texts[texts.indexOf(label) - 1];
};

test("overview counts come from the server's volatile lists", async () => {
  const requests: string[] = [];
  const app = await openOverview({
    [`GET ${server}/api/stock/volatile*`]: (req: any) => {
      requests.push(req.url);
      return {
        body: {
          due_products: [{ product_id: 1 }, { product_id: 2 }],
          overdue_products: [],
          expired_products: [{ product_id: 1 }, { product_id: 2 }, { product_id: 3 }],
          missing_products: [{ id: 2 }],
        },
      };
    },
  });
  await app.waitFor("due within 5 days");
  expect(figure(app, "overdue")).toBe("0");
  expect(figure(app, "expired")).toBe("3");
  expect(figure(app, "due within 5 days")).toBe("2");
  expect(figure(app, "below minimum")).toBe("1");
  expect(requests[0]).toContain("due_soon_days=5");
});

test("overview counts fall back to the stock dates when the volatile call fails", async () => {
  const app = await openOverview({
    [`GET ${server}/api/stock/volatile*`]: {
      status: 500,
      body: { message: "Broken" },
    },
  });
  await app.waitFor("due within 5 days");
  expect(figure(app, "overdue")).toBe("1");
  expect(figure(app, "due within 5 days")).toBe("0");
  expect(app.texts()).not.toContain("expired");
  expect(app.texts()).not.toContain("below minimum");
});
