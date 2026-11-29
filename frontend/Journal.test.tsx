import { expect, open, test, type App } from "nsh/test";
import { network, server } from "./test-fixtures";

const entry = "./App.tsx";
/** Connect with the development key and open the Journal destination (desktop width). */
async function start(stubs: Record<string, unknown>): Promise<App> {
  const app = await open(entry, { network: { ...network, ...stubs } as never, width: 1280 });
  await app.press("Use development API key");
  await app.press("Connect");
  await app.waitFor("Oats");
  await app.press("Journal");
  return app;
}
const booking = (id: number, patch: Record<string, unknown>): Record<string, unknown> => ({
  id,
  product_id: 1,
  product_name: "Oats",
  amount: 2,
  qu_name: "pack",
  qu_name_plural: "packs",
  row_created_timestamp: "2026-11-20 08:15:00",
  transaction_type: "purchase",
  location_id: 1,
  location_name: "Pantry",
  user_display_name: "Admin",
  note: null,
  stock_id: `s${id}`,
  spoiled: 0,
  undone: 0,
  undone_timestamp: null,
  correlation_id: null,
  ...patch,
});

test("stock journal filters by type, asks before undoing a booking and shows it undone", async () => {
  let rows = [
    booking(1, {}),
    booking(2, {
      transaction_type: "consume",
      amount: -1,
      spoiled: 1,
      row_created_timestamp: "2026-11-21 19:00:00",
    }),
  ];
  const undone: string[] = [];
  const app = await start({
    [`GET ${server}/api/v2/stock/journal?*`]: () => ({
      body: {
        rows: rows.toReversed(),
        products: [{ id: 1, name: "Oats" }],
        locations: [{ id: 1, name: "Pantry" }],
        users: [],
        transaction_types: ["consume", "purchase"],
      },
    }),
    [`POST ${server}/api/stock/bookings/*/undo`]: (req: { url: string }) => {
      undone.push(req.url);
      rows = rows.map((r) =>
        r.id === 2 ? { ...r, undone: 1, undone_timestamp: "2026-11-22 10:00:00" } : r,
      );
      return { body: { id: 2, undone: true } };
    },
  });
  await app.waitFor("Stock bookings");
  expect(app.texts()).toContain("-1 pack");
  expect(app.texts().join(" ")).toContain("Spoiled");
  expect(app.texts()).toContain("2 packs");
  await app.press("Undo consumed Oats");
  await app.waitFor("Confirm undo");
  await app.press("Keep it");
  expect(app.shows("Confirm undo")).toBe(false);
  expect(undone).toEqual([]);
  await app.press("Undo consumed Oats");
  await app.press("Confirm undo");
  await app.waitFor("Booking undone.");
  expect(undone).toEqual([`${server}/api/stock/bookings/2/undo`]);
  expect(app.texts().join(" ")).toContain("Undone");
  expect(app.count("Undo consumed Oats")).toBe(0);
});

test("spending report ranks totals and regroups by product group", async () => {
  const asked: string[] = [];
  const app = await start({
    [`GET ${server}/api/system/config`]: { body: { CURRENCY: "EUR" } },
    [`GET ${server}/api/v2/stock/reports/spendings*`]: (req: { url: string }) => {
      asked.push(req.url);
      return {
        body: req.url.includes("group_by=productgroup")
          ? {
              group_by: "productgroup",
              rows: [{ id: null, name: null, total: 9 }],
              product_groups: [],
            }
          : {
              group_by: "product",
              rows: [
                { id: 1, name: "Oats", total: 3 },
                { id: 2, name: "Whole Milk", total: 7, group_name: "Dairy" },
              ],
              product_groups: [{ id: 1, name: "Dairy" }],
            },
      };
    },
  });
  await app.press("Spending");
  await app.waitFor("Total spent");
  const texts = app.texts();
  expect(texts.lastIndexOf("Whole Milk")).toBeLessThan(texts.lastIndexOf("Oats"));
  expect(texts).toContain("70%");
  expect(texts.join(" ")).toContain("10.00");
  expect(asked[0]).toContain("group_by=product");
  expect(asked[0]).toContain("start_date=");
  await app.press("Product groups");
  await app.waitFor("No group");
  expect(asked.at(-1)).toContain("group_by=productgroup");
  expect(asked.at(-1)).not.toContain("product_group=");
});

test("chore journal undoes a completion after confirmation", async () => {
  let undone = 0;
  const app = await start({
    [`GET ${server}/api/v2/chores/journal*`]: () => ({
      body: {
        rows: [
          {
            id: 5,
            chore_id: 1,
            record_id: 1,
            record_name: "Water plants",
            tracked_time: "2026-11-25 09:30:00",
            done_by_user_id: 1,
            skipped: 0,
            undone,
            undone_timestamp: undone ? "2026-11-26 10:00:00" : null,
            track_date_only: 0,
          },
        ],
        records: [{ id: 1, name: "Water plants" }],
        users: [{ id: 1, username: "admin", display_name: "Admin" }],
        months: "12",
        selected_id: null,
      },
    }),
    [`POST ${server}/api/chores/executions/5/undo`]: () => {
      undone = 1;
      return { status: 204 };
    },
  });
  await app.press("Chores done");
  await app.waitFor("Water plants");
  expect(app.texts().join(" ")).toContain("Done · Admin");
  await app.press("Undo completion of Water plants");
  await app.press("Confirm undo");
  await app.waitFor("Completion undone.");
  expect(undone).toBe(1);
  expect(app.count("Undo completion of Water plants")).toBe(0);
});
