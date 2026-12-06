import { open, type App, type OpenOptions } from "nsh/test";

export const server = "http://127.0.0.1:8000";
export const products = [
  {
    id: 1,
    name: "Oats",
    qu_id_stock: 1,
    qu_id_purchase: 1,
    location_id: 1,
    min_stock_amount: 0,
    default_best_before_days: 7,
  },
  {
    id: 2,
    name: "Whole Milk",
    qu_id_stock: 2,
    qu_id_purchase: 2,
    location_id: 2,
    min_stock_amount: 0,
  },
];
export const units = [
  { id: 1, name: "pack", name_plural: "packs" },
  { id: 2, name: "litre", name_plural: "litres" },
];
export const network = {
  [`POST ${server}/api/v2/download-links`]: (req: any) => {
    const { path } = JSON.parse(req.body ?? "{}");
    return {
      body: {
        url: `${path}${path.includes("?") ? "&" : "?"}download_token=test-token`,
        expires_at: 1,
      },
    };
  },
  [`GET ${server}/api/system/info`]: {
    body: { grocy_version: { Version: "4.5.0" } },
  },
  [`GET ${server}/api/v2/stock/overview`]: {
    body: {
      rows: [
        {
          product_id: 1,
          product_name: "Oats",
          amount: 3,
          unit_label: "packs",
          location_names: [],
          best_before_date: "2999-12-31",
        },
      ],
    },
  },
  [`GET ${server}/api/objects/products`]: { body: products },
  [`GET ${server}/api/objects/locations`]: {
    body: [
      { id: 1, name: "Pantry" },
      { id: 2, name: "Fridge" },
    ],
  },
  [`GET ${server}/api/objects/product_groups`]: { body: [] },
  [`GET ${server}/api/objects/quantity_units`]: { body: units },
  [`GET ${server}/api/stock/products/*/entries`]: { body: [] },
  [`GET ${server}/api/v2/nutrition/proposals`]: { body: [] },
  [`GET ${server}/api/v2/products/*/nutrition/revisions`]: { body: [] },
};

/**
 * Opens the app as `open` does (on the fixture `network` when no network is given),
 * connects with the development key, waits for the stock list, then presses `screen`
 * (a destination, or the steps that lead to it) when given.
 */
export async function openSignedIn(
  options: OpenOptions & { screen?: string | string[] } = {},
): Promise<App> {
  const { screen, ...rest } = options;
  const app = await open("./App.tsx", { network, ...rest });
  await app.press("Use development API key");
  await app.press("Connect");
  await app.waitFor("Oats");
  for (const step of [screen ?? []].flat()) await app.press(step);
  return app;
}

/**
 * Waits for `message` when given, then for the panel to finish closing. An action shows
 * its message before its panel closes, and a closing panel still covers the screen.
 */
export async function waitForPanelClosed(app: App, message?: string): Promise<void> {
  if (message) await app.waitFor(message);
  await app.waitFor("label:Close", { state: "gone" });
}
