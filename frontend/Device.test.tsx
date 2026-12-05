import { expect, open, test } from "nsh/test";
import { offlineLabel } from "./OfflineIndicator";
import { parseScanMessage, scanFailure } from "./scanner";
import { network, server } from "./test-fixtures";

const lists = { [`GET ${server}/api/v2/shopping-lists`]: { body: [{ id: 1, name: "Weekly" }] } };
const oats = { id: 1, product_id: 1, amount: 2, qu_id: 1, note: "", done: 0 };
const milk = { id: 2, product_id: 2, amount: 1, qu_id: 2, note: "", done: 0 };

test("the system appearance selects the dark tokens and a saved choice overrides it", async () => {
  const light = await open("./App.tsx", { network });
  const lightColor = light.viewStyle("API key")?.backgroundColor;
  light.dispose();
  const dark = await open("./App.tsx", { network, colorScheme: "dark" });
  const darkColor = dark.viewStyle("API key")?.backgroundColor;
  dark.dispose();
  expect(darkColor).not.toBe(lightColor);
  const saved = await open("./App.tsx", {
    network,
    colorScheme: "dark",
    storage: { "grocy.appearance": "light" },
  });
  await saved.waitUntil(() => saved.viewStyle("API key")?.backgroundColor === lightColor);
});

test("choosing an appearance in Settings is applied and persisted", async () => {
  const app = await open("./App.tsx", { network });
  await app.press("Use development API key");
  await app.press("Connect");
  await app.waitFor("Oats");
  await app.press("Settings");
  await app.press("Dark");
  expect(app.storage()["grocy.appearance"]).toBe("dark");
});

test("a scan that cannot run explains the manual route and keeps the field", async () => {
  const app = await open("./App.tsx", {
    network,
    modules: { nsh: { "WebView.available": () => false } },
  });
  await app.press("Use development API key");
  await app.press("Connect");
  await app.waitFor("Oats");
  await app.press("Batch");
  await app.press("Scan barcode with camera");
  await app.waitFor(scanFailure("unavailable"));
  await app.type("Scan or enter barcode", "123");
  expect(app.value("Scan or enter barcode")).toBe("123");
});

test("scanner messages map to codes and to manual-entry guidance", () => {
  expect(parseScanMessage('{"type":"code","value":" 4006381333931 "}')).toEqual({
    type: "code",
    value: "4006381333931",
  });
  expect(parseScanMessage('{"type":"denied"}')).toEqual({ type: "denied" });
  expect(parseScanMessage('{"type":"code","value":""}')).toEqual({ type: "error" });
  expect(parseScanMessage("not json")).toEqual({ type: "error" });
  expect(scanFailure("denied")).toContain("denied");
  expect(scanFailure("unsupported")).toContain("connected scanner");
});

test("offline checks queue, show the indicator, and replay in order on reconnect", async () => {
  let down = false;
  const puts: string[] = [];
  const route = (path: string, body: unknown) => () => (down ? { error: "offline" } : { body });
  const app = await open("./App.tsx", {
    network: {
      ...network,
      ...lists,
      [`GET ${server}/api/v2/shopping-lists`]: route("lists", [{ id: 1, name: "Weekly" }]),
      [`GET ${server}/api/v2/shopping-lists/1`]: route("list", { items: [oats, milk] }),
      [`GET ${server}/api/objects/products`]: route("products", [
        { id: 1, name: "Oats", qu_id_stock: 1 },
        { id: 2, name: "Whole Milk", qu_id_stock: 2 },
      ]),
      [`GET ${server}/api/objects/quantity_units`]: route("units", [
        { id: 1, name: "packs" },
        { id: 2, name: "litres" },
      ]),
      [`PUT ${server}/api/objects/shopping_list/*`]: (req) => {
        if (down) return { error: "offline" };
        puts.push(`${req.url.split("/").pop()}:${JSON.parse(req.body ?? "{}").done}`);
        return { status: 204 };
      },
    },
  });
  await app.press("Use development API key");
  await app.press("Connect");
  await app.waitFor("Oats");
  await app.press("Shopping");
  await app.waitUntil(() => app.enabled("In-store mode"));
  await app.press("In-store mode");
  await app.waitFor("0 of 2 collected. Tap a product to check it off.");
  down = true;
  await app.setNetworkState({ kind: "none" });
  await app.press("Oats");
  await app.press("Whole Milk");
  await app.waitFor("Offline — 2 changes pending");
  expect(app.texts()).toContain("2 of 2 collected. Tap a product to check it off.");
  expect(puts).toEqual([]);
  down = false;
  await app.setNetworkState({ kind: "wifi" });
  await app.waitUntil(() => puts.length === 2);
  expect(puts).toEqual(["1:1", "2:1"]);
  await app.waitUntil(() => !app.texts().some((t) => t.includes("pending")));
  expect(Object.values(app.storage()).join("")).not.toContain("dev-key");
});

test("the indicator wording covers pending, offline and saved-list states", () => {
  expect(offlineLabel(0, false)).toBe("");
  expect(offlineLabel(1, true)).toBe("Offline — 1 change pending");
  expect(offlineLabel(0, true)).toBe("Offline — showing saved lists");
  expect(offlineLabel(3, false)).toBe("3 changes pending");
});
