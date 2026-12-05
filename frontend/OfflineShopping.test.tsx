import { expect, open, test } from "nsh/test";
import { scanFailure } from "./scanner";
import { network, server } from "./test-fixtures";

const oats = { id: 1, product_id: 1, amount: 2, qu_id: 1, note: "", done: 0 };

/** A server that can be switched off, and a log of every write it received. */
function flaky(items: unknown[]) {
  const state = { down: false, writes: [] as string[] };
  const route = (body: unknown) => () => (state.down ? { error: "offline" } : { body });
  const write = (name: string, reply: unknown) => (req: { url: string; body?: string }) => {
    if (state.down) return { error: "offline" };
    state.writes.push(`${name} ${req.url.replace(server, "")} ${req.body ?? ""}`.trim());
    return reply;
  };
  const net = {
    ...network,
    [`GET ${server}/api/v2/shopping-lists`]: route([{ id: 1, name: "Weekly" }]),
    [`GET ${server}/api/v2/shopping-lists/1`]: route({ items }),
    [`GET ${server}/api/objects/products`]: route([
      { id: 1, name: "Oats", qu_id_stock: 1, qu_id_purchase: 1 },
      { id: 2, name: "Whole Milk", qu_id_stock: 2, qu_id_purchase: 2 },
    ]),
    [`GET ${server}/api/objects/quantity_units`]: route([
      { id: 1, name: "packs" },
      { id: 2, name: "litres" },
    ]),
    [`POST ${server}/api/v2/shopping-lists/items`]: write("POST", { body: { id: 7 } }),
    [`PUT ${server}/api/objects/shopping_list/*`]: write("PUT", { status: 204 }),
    [`DELETE ${server}/api/objects/shopping_list/*`]: write("DELETE", { status: 204 }),
  };
  return { state, net };
}

async function openShopping(net: Record<string, unknown>) {
  const app = await open("./App.tsx", { network: net as any });
  await app.press("Use development API key");
  await app.press("Connect");
  await app.waitFor("Oats");
  await app.press("Shopping");
  await app.waitUntil(() => app.enabled("In-store mode"));
  return app;
}

test("an item added, edited and deleted offline replays with its real id", async () => {
  const { state, net } = flaky([oats]);
  const app = await openShopping(net);
  state.down = true;
  await app.setNetworkState({ kind: "none" });

  await app.press("Add item");
  await app.press("Product to add");
  await app.press("Whole Milk");
  await app.press("Add to list");
  await app.waitFor("Offline — 1 change pending");
  await app.waitUntil(() => !app.texts().includes("Product to add"));
  expect(app.texts()).toContain("Whole Milk");

  await app.press("Edit Whole Milk");
  await app.clear("Quantity (litres)");
  await app.type("Quantity (litres)", "3");
  await app.press("Save item");
  await app.waitFor("Offline — 2 changes pending");
  await app.waitUntil(() => !app.texts().includes("Save item"));
  expect(app.texts()).toContain("3 litres");

  await app.press("Edit Whole Milk");
  await app.press("Remove item");
  await app.press("Confirm remove item");
  await app.waitFor("Offline — 3 changes pending");
  await app.waitUntil(() => !app.texts().includes("Whole Milk"));
  expect(state.writes).toEqual([]);

  state.down = false;
  await app.setNetworkState({ kind: "wifi" });
  await app.waitUntil(() => state.writes.length === 3);
  expect(state.writes[0]).toContain("POST /api/v2/shopping-lists/items");
  expect(state.writes[0]).toContain('"product_id":2');
  expect(state.writes[1]).toBe('PUT /api/objects/shopping_list/7 {"amount":3,"note":""}');
  expect(state.writes[2]).toBe("DELETE /api/objects/shopping_list/7");
  expect(Object.values(app.storage()).join("")).not.toContain("dev-key");
});

test("an amount changed offline shows at once and replays on reconnect", async () => {
  const { state, net } = flaky([oats]);
  const app = await openShopping(net);
  state.down = true;
  await app.setNetworkState({ kind: "none" });
  await app.press("Edit Oats");
  await app.clear("Quantity (packs)");
  await app.type("Quantity (packs)", "5");
  await app.press("Save item");
  await app.waitFor("Offline — 1 change pending");
  await app.waitUntil(() => !app.texts().includes("Save item"));
  expect(app.texts()).toContain("5 packs");
  state.down = false;
  await app.setNetworkState({ kind: "wifi" });
  await app.waitUntil(() => state.writes.length === 1);
  expect(state.writes[0]).toBe('PUT /api/objects/shopping_list/1 {"amount":5,"note":""}');
});

test("Put away is refused offline and the checked item stays", async () => {
  const { state, net } = flaky([{ ...oats, done: 1 }]);
  const app = await openShopping(net);
  state.down = true;
  await app.setNetworkState({ kind: "none" });
  await app.press("Put away 1 item");
  await app.waitFor(
    "Put away needs a connection to the server. Your checks are saved and stay on the list.",
  );
  expect(app.texts()).toContain("Oats");
  expect(state.writes).toEqual([]);
});

test("Stock barcode entry has a scan button that falls back to typing", async () => {
  const app = await open("./App.tsx", {
    network,
    modules: { nsh: { "WebView.available": () => false } },
  });
  await app.press("Use development API key");
  await app.press("Connect");
  await app.waitFor("Oats");
  await app.press("Barcode entry");
  await app.press("Scan barcode with camera");
  await app.waitFor(scanFailure("unavailable"));
  await app.type("Barcode", "123");
  expect(app.value("Barcode")).toBe("123");
});
