import { expect, test } from "nsh/test";
import { network, openSignedIn, products, server, waitForPanelClosed } from "./test-fixtures";
const stockNetwork = {
  ...network,
  [`GET ${server}/api/objects/product_groups`]: { body: [] },
};

test("barcode lookup recovers from unknown codes and opens a reviewed purchase", async () => {
  let booked = 0;
  const app = await openSignedIn({
    network: {
      ...stockNetwork,
      [`GET ${server}/api/stock/products/by-barcode/unknown`]: {
        status: 400,
        body: { error_message: "No product found" },
      },
      [`GET ${server}/api/stock/products/by-barcode/123456`]: {
        body: { product: products[0], stock_amount: 3 },
      },
      [`POST ${server}/api/stock/products/1/add`]: () => {
        booked++;
        return { body: [{ transaction_id: "scan-purchase" }] };
      },
    },
  });
  await app.press("Barcode entry");
  await app.type("Barcode", "unknown");
  await app.press("Look up barcode");
  await app.waitFor(
    "Barcode lookup failed: No product found Check the code or add the product in Settings.",
  );
  expect(app.value("Barcode")).toBe("unknown");
  await app.press("Barcode action");
  await app.press("Purchase");
  await app.clear("Barcode");
  await app.type("Barcode", "123456");
  await app.press("Look up barcode");
  await app.waitFor("Add to stock");
  expect(booked).toBe(0);
  await app.press("Add to stock");
  await app.waitFor("Purchase added.");
  expect(booked).toBe(1);
  expect(app.texts()).toContain("Undo stock change");
  expect(app.value("Barcode")).toBe("");
});

test("a camera scan that cannot run on Stock explains the manual route", async () => {
  const app = await openSignedIn({
    network,
    modules: { nsh: { "WebView.available": () => false } },
  });
  await app.press("Barcode entry");
  await app.press("Scan barcode with camera");
  await app.waitFor(
    "Camera scanning is not available on this device. Type the barcode or use a connected scanner instead.",
  );
});

test("stock filters combine status and location and can reveal all products again", async () => {
  const app = await openSignedIn({ network: stockNetwork });
  await app.press("Filter and sort");
  await app.press("Stock status");
  await app.press("Out of stock");
  expect(app.texts()).toContain("Whole Milk");
  expect(app.texts()).not.toContain("Oats");
  await app.press("Stock location");
  await app.press("Pantry");
  expect(app.texts()).toContain("No products match these filters.");
  await app.press("Close");
  await waitForPanelClosed(app);
  await app.press("Show all products");
  expect(app.texts()).toContain("Oats");
  expect(app.texts()).toContain("Whole Milk");
});

test("one-tap use shows the quick-use amount as a figure", async () => {
  const app = await openSignedIn({
    network: {
      ...stockNetwork,
      [`GET ${server}/api/objects/products`]: {
        body: [{ ...products[0], quick_consume_amount: 0.333333333 }, products[1]],
      },
    },
  });
  await app.waitFor("Use 0.3333");
  expect(app.texts()).not.toContain("Use 0.333333333");
});

test("products on the server's volatile lists need attention", async () => {
  const app = await openSignedIn({
    network: {
      ...stockNetwork,
      [`GET ${server}/api/stock/volatile*`]: {
        body: {
          due_products: [],
          overdue_products: [{ product_id: 1 }],
          expired_products: [],
          missing_products: [{ id: 2, name: "Whole Milk" }],
        },
      },
    },
  });
  await app.waitFor("Below min");
  expect(app.texts()).toContain("Needs attention");
  expect(app.texts()).not.toContain("Everything else");
});
