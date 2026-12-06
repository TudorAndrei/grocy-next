import { expect, test } from "nsh/test";
import { network, openSignedIn, products, server } from "./test-fixtures";

const stockNetwork = {
  ...network,
  [`GET ${server}/api/objects/product_groups`]: { body: [] },
};

test("a product sheet shows its price history and merges another product after a named confirmation", async () => {
  let catalog = products.slice();
  const merges: string[] = [];
  const app = await openSignedIn({
    network: {
      ...stockNetwork,
      [`GET ${server}/api/objects/products`]: () => ({ body: catalog }),
      [`GET ${server}/api/stock/products/1/price-history`]: {
        body: [
          {
            date: "2026-10-01",
            price: 2.5,
            shopping_location: { id: 1, name: "Corner Shop" },
          },
          { date: "2026-09-01", price: 2, shopping_location: null },
        ],
      },
      [`POST ${server}/api/stock/products/1/merge/2`]: () => {
        merges.push("1/2");
        catalog = catalog.filter((r) => r.id !== 2);
        return { status: 204 };
      },
    },
  });
  await app.press("View Oats");
  await app.waitFor("Corner Shop");
  expect(app.texts()).toContain("2.50 per pack");
  expect(app.texts()).toContain("2.00 per pack");

  await app.press("Merge another product into this one");
  await app.press("Product to merge in");
  await app.press("Whole Milk");
  await app.press("Review merge");
  await app.waitFor(
    "Merge Whole Milk into Oats? Its stock, history, barcodes and shopping items move to Oats, and Whole Milk is deleted. This cannot be undone.",
  );
  expect(merges).toEqual([]);
  await app.press("Confirm merge");
  await app.waitFor("Whole Milk merged into Oats.");
  expect(merges).toEqual(["1/2"]);
});

test("a product sheet counts its stock and each entry in the unit's singular or plural", async () => {
  const app = await openSignedIn({
    network: {
      ...stockNetwork,
      [`GET ${server}/api/stock/products/*/entries`]: {
        body: [
          { id: 1, product_id: 1, amount: 2, best_before_date: "2999-12-31", location_id: 1 },
          { id: 2, product_id: 1, amount: 1, best_before_date: "2999-12-31", location_id: 1 },
        ],
      },
    },
  });
  await app.press("View Oats");
  await app.waitFor("2 packs");
  expect(app.texts()).toContain("1 pack");
  // The stock row behind the sheet says "3 packs" too; the sheet's total must not be singular.
  expect(app.texts()).not.toContain("3 pack");
});

test("a location's contents open as a list that adds up each product", async () => {
  const app = await openSignedIn({
    network: {
      ...stockNetwork,
      [`GET ${server}/api/stock/locations/1/entries`]: {
        body: [
          {
            id: 1,
            product_id: 1,
            amount: 2,
            best_before_date: "2999-12-31",
            location_id: 1,
          },
          {
            id: 2,
            product_id: 1,
            amount: 1,
            best_before_date: "2999-12-31",
            location_id: 1,
          },
          {
            id: 3,
            product_id: 2,
            amount: 4,
            best_before_date: "2999-12-31",
            location_id: 1,
          },
        ],
      },
    },
  });
  await app.press("Filter and sort");
  await app.press("Stock location");
  await app.press("Pantry");
  await app.press("Show what is in Pantry");
  await app.waitFor("Pantry contents");
  await app.waitFor("3 packs");
  expect(app.texts()).toContain("4 litres");
  expect(app.texts()).toContain("Whole Milk");
});

test("an unknown barcode can be looked up online and reviewed before anything is saved", async () => {
  const created: any[] = [];
  const attached: any[] = [];
  const bookings: any[] = [];
  const app = await openSignedIn({
    network: {
      ...stockNetwork,
      [`GET ${server}/api/stock/products/by-barcode/5000`]: {
        status: 400,
        body: { error_message: "No product found" },
      },
      [`GET ${server}/api/stock/barcodes/external-lookup/5000`]: {
        body: {
          name: "Pancake mix",
          location_id: 2,
          qu_id_stock: 1,
          qu_id_purchase: 1,
        },
      },
      [`POST ${server}/api/objects/products`]: (req) => {
        created.push(JSON.parse(req.body ?? "{}"));
        return { body: { created_object_id: "3" } };
      },
      [`POST ${server}/api/objects/product_barcodes`]: (req) => {
        attached.push(JSON.parse(req.body ?? "{}"));
        return { body: { created_object_id: "9" } };
      },
      [`POST ${server}/api/stock/products/3/add`]: (req) => {
        bookings.push(JSON.parse(req.body ?? "{}"));
        return { body: [{ transaction_id: "t" }] };
      },
    },
  });
  await app.press("Barcode entry");
  await app.type("Barcode", "5000");
  await app.press("Look up barcode");
  await app.waitFor("Look up online");
  await app.press("Look up online");
  await app.waitFor(
    "Found online: Pancake mix. Review it before anything is saved, or add it now.",
  );
  expect(created).toEqual([]);
  await app.press("Review in purchase form");
  expect(app.value("New product name")).toBe("Pancake mix");
  await app.press("Add to stock");
  await app.waitFor("Purchase added.");
  expect(created).toEqual([
    { name: "Pancake mix", qu_id_stock: 1, qu_id_purchase: 1, location_id: 2 },
  ]);
  expect(attached).toEqual([{ product_id: 3, barcode: "5000" }]);
  expect(bookings.length).toBe(1);
});

test("adding a product from the online lookup sends add=true and opens the new product", async () => {
  const lookups: string[] = [];
  const app = await openSignedIn({
    network: {
      ...stockNetwork,
      [`GET ${server}/api/stock/products/by-barcode/5000`]: {
        status: 400,
        body: { error_message: "No product found" },
      },
      [`GET ${server}/api/stock/barcodes/external-lookup/5000*`]: (req) => {
        lookups.push(req.url);
        return {
          body: req.url.includes("add=true")
            ? { id: 2, name: "Whole Milk" }
            : {
                name: "Whole Milk",
                location_id: 2,
                qu_id_stock: 2,
                qu_id_purchase: 2,
              },
        };
      },
    },
  });
  await app.press("Barcode entry");
  await app.type("Barcode", "5000");
  await app.press("Look up barcode");
  await app.press("Look up online");
  await app.waitFor("Found online: Whole Milk. Review it before anything is saved, or add it now.");
  expect(lookups.some((url) => url.includes("add=true"))).toBe(false);
  await app.press("Add product now");
  await app.waitFor("Merge another product into this one");
  expect(lookups.filter((url) => url.includes("add=true")).length).toBe(1);
});

test("online lookup explains a server without a barcode plugin", async () => {
  const app = await openSignedIn({
    network: {
      ...stockNetwork,
      [`GET ${server}/api/stock/products/by-barcode/5000`]: {
        status: 400,
        body: { error_message: "No product found" },
      },
      [`GET ${server}/api/stock/barcodes/external-lookup/5000`]: {
        status: 400,
        body: { error_message: "No barcode lookup plugin defined" },
      },
    },
  });
  await app.press("Barcode entry");
  await app.type("Barcode", "5000");
  await app.press("Look up barcode");
  await app.press("Look up online");
  await app.waitFor(
    "Online lookup is not set up on this server. Ask an administrator to choose a barcode lookup plugin, or create the product by hand.",
  );
});

test("status counts come from the server's volatile stock lists", async () => {
  const app = await openSignedIn({
    network: {
      ...stockNetwork,
      [`GET ${server}/api/stock/volatile*`]: {
        body: {
          due_products: [],
          overdue_products: [{ product_id: 1 }],
          expired_products: [{ product_id: 1 }],
          missing_products: [{ id: 2, name: "Whole Milk" }],
        },
      },
    },
  });
  await app.waitFor("Overdue");
  expect(app.texts()).toContain("Expired");
  expect(app.texts()).toContain("Below min");
  expect(app.texts()).not.toContain("Due soon");
});
