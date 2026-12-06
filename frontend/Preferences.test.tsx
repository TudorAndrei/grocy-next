import { expect, test } from "nsh/test";
import { addDays, dateISO } from "./format";
import { network, openSignedIn, server } from "./test-fixtures";

const link = `${server}/api/calendar/ical?secret=abc123`;
const calendar = {
  [`GET ${server}/api/calendar/ical/sharing-link`]: { body: { url: link } },
  [`GET ${server}/api/v2/shopping-lists`]: {
    body: [
      { id: 1, name: "Groceries" },
      { id: 2, name: "Hardware" },
    ],
  },
};
const stored = {
  stock_due_soon_days: "5",
  chores_due_soon_days: "5",
  batteries_due_soon_days: "5",
  tasks_due_soon_days: "5",
  chores_overview_swap_tracking_buttons: "0",
  stock_default_consume_amount: "1",
  shopping_list_auto_add_below_min_stock_amount_list_id: "1",
};

async function openPreferences(settings: Record<string, string>, extra = {}) {
  const app = await openSignedIn({
    network: {
      ...network,
      ...calendar,
      [`GET ${server}/api/user/settings`]: () => ({ body: settings }),
      ...extra,
    },
  });
  await app.press("Settings");
  await app.press("Preferences");
  await app.waitFor("Save preferences");
  return app;
}

test("preferences save each changed setting for the signed-in user", async () => {
  const writes: Record<string, unknown> = {};
  const app = await openPreferences(stored, {
    [`PUT ${server}/api/user/settings/*`]: (req: any) => {
      writes[decodeURIComponent(req.url.split("/").pop())] = JSON.parse(req.body ?? "{}").value;
      return { status: 204 };
    },
  });
  await app.waitUntil(() => app.value("Stock due soon (days)") === "5");
  await app.clear("Stock due soon (days)");
  await app.type("Stock due soon (days)", "2");
  await app.clear("Quick use amount when a product has none");
  await app.type("Quick use amount when a product has none", "2");
  await app.press("Shopping list for items below minimum stock");
  await app.press("Hardware");
  await app.press("Chores: track at the scheduled time first, with Track now in the menu");
  await app.press("Save preferences");
  await app.waitFor("Preferences saved.");
  expect(writes).toEqual({
    stock_due_soon_days: 2,
    chores_due_soon_days: 5,
    batteries_due_soon_days: 5,
    tasks_due_soon_days: 5,
    stock_default_consume_amount: 2,
    chores_overview_swap_tracking_buttons: true,
    shopping_list_auto_add_below_min_stock_amount_list_id: 2,
  });
});

test("an invalid day count is refused before anything is sent, and reset deletes the settings", async () => {
  const writes: string[] = [],
    deletes: string[] = [];
  const app = await openPreferences(stored, {
    [`PUT ${server}/api/user/settings/*`]: (req: any) => {
      writes.push(req.url);
      return { status: 204 };
    },
    [`DELETE ${server}/api/user/settings/*`]: (req: any) => {
      deletes.push(decodeURIComponent(req.url.split("/").pop()));
      return { status: 204 };
    },
  });
  await app.waitUntil(() => app.value("Tasks due soon (days)") === "5");
  await app.clear("Tasks due soon (days)");
  await app.type("Tasks due soon (days)", "soon");
  await app.press("Save preferences");
  await app.waitFor("Tasks due soon (days): enter a whole number of days, zero or more.");
  expect(writes).toEqual([]);
  await app.press("Reset preferences");
  await app.waitFor("Preferences reset to the server defaults.");
  expect(deletes.toSorted()).toEqual(Object.keys(stored).toSorted());
});

/** A stock overview row of one item, best before `days` from today. */
const row = (product_id: number, product_name: string, days: number) => ({
  product_id,
  product_name,
  amount: 1,
  best_before_date: addDays(dateISO(), days),
});

test("the due-soon preference changes what the overview counts", async () => {
  const asked: string[] = [];
  const app = await openSignedIn({
    network: {
      ...network,
      [`GET ${server}/api/user/settings`]: {
        body: { ...stored, stock_due_soon_days: "2" },
      },
      [`GET ${server}/api/v2/stock/overview`]: {
        body: { rows: [row(1, "Oats", 1), row(2, "Whole Milk", 3)] },
      },
      // No volatile lists: the overview counts by the dates and the due-soon days.
      [`GET ${server}/api/stock/volatile*`]: (req: any) => {
        asked.push(req.url);
        return { status: 500, body: { message: "Broken" } };
      },
      [`GET ${server}/api/v2/shopping-lists`]: { body: [] },
      [`GET ${server}/api/objects/recipes`]: { body: [] },
    },
    screen: "Overview",
  });
  await app.waitFor("due within 2 days");
  const texts = app.texts();
  expect(texts[texts.indexOf("due within 2 days") - 1]).toBe("1");
  expect(asked.at(-1)).toContain("due_soon_days=2");
});

test("the calendar link is shown, copied and opened for download", async () => {
  const app = await openPreferences(stored);
  await app.waitFor(`text:${link}`);
  await app.press("Copy calendar link");
  await app.waitFor("Link copied.");
  expect(app.clipboard()).toBe(link);
  await app.press("Download calendar");
  await app.waitFor("Calendar opened.");
  expect(app.openedUrls()).toEqual([link]);
});
