import { expect, test } from "nsh/test";
import { network, openSignedIn, products, server } from "./test-fixtures";

const printers = {
  [`GET ${server}/api/system/config`]: {
    body: {
      FEATURE_FLAG_LABEL_PRINTER: true,
      FEATURE_FLAG_THERMAL_PRINTER: true,
      LABEL_PRINTER_RUN_SERVER: true,
    },
  },
};
const base64 = (name: string) => btoa(name);

test("a product picture is uploaded, linked, replaced and removed after confirmation", async () => {
  let saved = products.map((r) => ({
    ...r,
    picture_file_name: null as string | null,
  }));
  const uploads: string[] = [],
    deleted: string[] = [];
  const app = await openSignedIn({
    network: {
      ...network,
      ...printers,
      [`GET ${server}/api/objects/products`]: () => ({ body: saved }),
      [`PUT ${server}/api/files/productpictures/*`]: (req) => {
        uploads.push(atob(req.url.split("/").pop()!));
        return { status: 204 };
      },
      [`GET ${server}/api/files/productpictures/*`]: {
        headers: { "content-type": "image/png" },
        body: "png",
      },
      [`DELETE ${server}/api/files/productpictures/*`]: (req) => {
        deleted.push(atob(req.url.split("/").pop()!));
        return { status: 204 };
      },
      [`PUT ${server}/api/objects/products/1`]: (req) => {
        const body = JSON.parse(req.body ?? "{}");
        saved = saved.map((r) => (r.id === 1 ? { ...r, ...body } : r));
        return { status: 204 };
      },
    },
  });
  app.onPick(() => [
    {
      name: "oats box.png",
      type: "image/png",
      data: new Uint8Array([1, 2, 3]),
    },
  ]);
  await app.press("View Oats");
  await app.press("Add picture");
  await app.waitFor("Picture saved.");
  expect(uploads.length).toBe(1);
  expect(uploads[0]).toMatch(/^[a-z0-9]+_oats-box\.png$/);
  expect(saved[0].picture_file_name).toBe(uploads[0]);
  await app.waitFor("Picture of Oats");

  await app.press("Replace picture");
  await app.waitFor("Picture saved.");
  expect(uploads.length).toBe(2);
  expect(deleted).toEqual([uploads[0]]);
  expect(saved[0].picture_file_name).toBe(uploads[1]);

  await app.press("Remove picture");
  await app.press("Keep picture");
  expect(saved[0].picture_file_name).toBe(uploads[1]);
  await app.press("Remove picture");
  await app.press("Confirm removal");
  await app.waitFor("Picture removed.");
  expect(saved[0].picture_file_name).toBe(null);
  expect(deleted).toEqual([uploads[0], uploads[1]]);
  expect(app.texts()).toContain("Add picture");
});

test("product and stock entry labels print, and a missing printer explains what to check", async () => {
  let printed: string[] = [];
  const app = await openSignedIn({
    network: {
      ...network,
      ...printers,
      [`GET ${server}/api/stock/products/*/entries`]: {
        body: [
          {
            id: 7,
            product_id: 1,
            amount: 3,
            location_id: 1,
            best_before_date: "2999-12-31",
          },
        ],
      },
      [`GET ${server}/api/stock/products/1/printlabel`]: (req) => {
        printed.push(req.url);
        return printed.length === 1
          ? {
              status: 400,
              body: { error_message: "Label printer request failed" },
            }
          : { body: { product: "Oats" } };
      },
      [`GET ${server}/api/stock/entry/7/printlabel`]: (req) => {
        printed.push(req.url);
        return { body: { product: "Oats" } };
      },
    },
  });
  await app.press("View Oats");
  await app.press("Print label");
  await app.waitFor(
    "The label printer did not respond. Check the label printer webhook in the server settings.",
  );
  await app.press("Print label");
  await app.waitFor("Label sent to the printer.");
  await app.press("Print label for 3 packs in Pantry");
  await app.waitUntil(() => printed.length === 3);
  expect(printed[2]).toBe(`${server}/api/stock/entry/7/printlabel`);
});

test("labels stay hidden without a label printer and a client-side printer is explained", async () => {
  const app = await openSignedIn({
    network: {
      ...network,
      [`GET ${server}/api/system/config`]: {
        body: {
          FEATURE_FLAG_LABEL_PRINTER: false,
          FEATURE_FLAG_THERMAL_PRINTER: false,
        },
      },
    },
  });
  await app.press("View Oats");
  await app.waitFor("Add picture");
  expect(app.texts()).not.toContain("Print label");

  const client = await openSignedIn({
    network: {
      ...network,
      [`GET ${server}/api/system/config`]: {
        body: {
          FEATURE_FLAG_LABEL_PRINTER: true,
          LABEL_PRINTER_RUN_SERVER: false,
        },
      },
    },
  });
  await client.press("View Oats");
  await client.press("Print label");
  await client.waitFor(
    "This server sends labels from the browser. Set LABEL_PRINTER_RUN_SERVER on the server to print from this app.",
  );
  expect(client.requests().some((r) => r.url.includes("printlabel"))).toBe(false);
});

test("a shopping list prints on the thermal printer and reports an unreachable printer", async () => {
  let attempts = 0;
  const app = await openSignedIn({
    network: {
      ...network,
      ...printers,
      [`GET ${server}/api/v2/shopping-lists`]: {
        body: [{ id: 4, name: "Groceries" }],
      },
      [`GET ${server}/api/v2/shopping-lists/4`]: { body: { items: [] } },
      [`GET ${server}/api/print/shoppinglist/thermal*`]: (req) => {
        expect(req.url).toBe(`${server}/api/print/shoppinglist/thermal?list=4&printHeader=true`);
        return ++attempts === 1
          ? {
              status: 400,
              body: {
                error_message: "Cannot initialise NetworkPrintConnector: refused",
              },
            }
          : { body: { result: "OK" } };
      },
    },
  });
  await app.press("Shopping");
  await app.press("Print list");
  await app.waitFor(
    "The thermal printer is not set up or cannot be reached. Check the printer settings on the server.",
  );
  await app.press("Print list");
  await app.waitFor("List sent to the printer.");
});

test("chores and batteries print labels from their rows", async () => {
  const printed: string[] = [];
  const app = await openSignedIn({
    network: {
      ...network,
      ...printers,
      [`GET ${server}/api/v2/tasks/overview*`]: {
        body: {
          rows: [{ id: 1, name: "Water plants", done: 0, due_date: null }],
        },
      },
      [`GET ${server}/api/v2/chores/overview`]: {
        body: {
          rows: [
            {
              chore_id: 2,
              name: "Clean fridge",
              next_estimated_execution_time: null,
            },
          ],
        },
      },
      [`GET ${server}/api/v2/batteries/overview`]: {
        body: { rows: [{ id: 3, name: "Scale", charge_interval_days: 0 }] },
      },
      [`GET ${server}/api/*/printlabel`]: (req) => {
        printed.push(req.url);
        return { body: {} };
      },
    },
  });
  await app.press("Chores");
  await app.waitFor("Clean fridge");
  expect(app.shows("Print label for Water plants")).toBe(false);
  await app.press("Print label for Clean fridge");
  await app.waitFor("Label sent to the printer.");
  await app.press("Print label for Scale");
  await app.waitUntil(() => printed.length === 2);
  expect(printed).toEqual([
    `${server}/api/chores/2/printlabel`,
    `${server}/api/batteries/3/printlabel`,
  ]);
});

test("an equipment manual is uploaded, opened, replaced and removed after confirmation", async () => {
  let saved: Record<string, unknown>[] = [
    { id: 1, name: "Blender", instruction_manual_file_name: null },
  ];
  const uploads: string[] = [],
    deleted: string[] = [];
  const app = await openSignedIn({
    network: {
      ...network,
      [`GET ${server}/api/objects/equipment`]: () => ({ body: saved }),
      [`PUT ${server}/api/files/equipmentmanuals/*`]: (req) => {
        uploads.push(atob(req.url.split("/").pop()!));
        return { status: 204 };
      },
      [`DELETE ${server}/api/files/equipmentmanuals/*`]: (req) => {
        deleted.push(atob(req.url.split("/").pop()!));
        return { status: 204 };
      },
      [`PUT ${server}/api/objects/equipment/1`]: (req) => {
        saved = [{ ...saved[0], ...JSON.parse(req.body ?? "{}") }];
        return { status: 204 };
      },
    },
  });
  app.onPick(() => [
    {
      name: "blender manual.pdf",
      type: "application/pdf",
      data: new Uint8Array([1, 2, 3]),
    },
  ]);
  await app.press("Settings");
  await app.press("Record type");
  await app.press("Equipment");
  await app.press("Edit Blender");
  await app.waitFor("No manual yet.");
  await app.press("Add manual");
  await app.waitFor("Manual saved.");
  expect(uploads.length).toBe(1);
  expect(uploads[0]).toMatch(/^[a-z0-9]+_blender-manual\.pdf$/);
  expect(saved[0].instruction_manual_file_name).toBe(uploads[0]);

  await app.press("Open manual");
  await app.waitFor("Manual opened.");
  expect(app.openedUrls()).toEqual([
    `${server}/api/files/equipmentmanuals/${base64(uploads[0])}?download_token=test-token`,
  ]);

  await app.press("Replace manual");
  await app.waitUntil(() => uploads.length === 2);
  expect(deleted).toEqual([uploads[0]]);
  expect(saved[0].instruction_manual_file_name).toBe(uploads[1]);

  await app.press("Remove manual");
  await app.press("Keep manual");
  expect(saved[0].instruction_manual_file_name).toBe(uploads[1]);
  await app.press("Remove manual");
  await app.press("Confirm manual removal");
  await app.waitFor("Manual removed.");
  expect(saved[0].instruction_manual_file_name).toBe(null);
  expect(deleted).toEqual([uploads[0], uploads[1]]);
});

const grocycodeRoutes = {
  ...network,
  [`GET ${server}/api/v2/recipes/overview`]: {
    body: [{ id: 1, name: "Soup", desired_servings: 2, missing_products_count: 0 }],
  },
  [`GET ${server}/api/recipes/fulfillment`]: { body: [] },
  [`GET ${server}/api/v2/meal-plan/calendar*`]: {
    body: { events: [], recipes: [], units: [], sections: [] },
  },
  [`GET ${server}/api/v2/recipes/1/view`]: {
    body: {
      recipe_id: 1,
      cards: [{ name: "Soup", desired_servings: 2, ingredients: [], preparation_html: "" }],
    },
  },
  [`GET ${server}/api/v2/tasks/overview*`]: { body: { rows: [] } },
  [`GET ${server}/api/v2/chores/overview`]: {
    body: { rows: [{ chore_id: 2, name: "Clean fridge", next_estimated_execution_time: null }] },
  },
  [`GET ${server}/api/v2/batteries/overview`]: { body: { rows: [] } },
};

test("product, recipe and chore sheets download their Grocycode through a download link", async () => {
  const cases: [string[], string][] = [
    [["View Oats"], "products/1"],
    [["Meals", "Recipes", "Soup"], "recipes/1"],
    [["Chores", "Options for Clean fridge"], "chores/2"],
  ];
  for (const [screen, path] of cases) {
    const app = await openSignedIn({ network: grocycodeRoutes, screen });
    await app.press("Download Grocycode");
    await app.waitFor("Grocycode opened.");
    expect(app.openedUrls()).toEqual([
      `${server}/api/v2/${path}/grocycode?download=true&download_token=test-token`,
    ]);
    app.dispose();
  }
});
