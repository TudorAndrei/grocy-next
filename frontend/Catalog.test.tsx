import { expect, open, test } from "nsh/test";
import { network, server } from "./test-fixtures";

async function openSettings(extra: Record<string, unknown>, type: string) {
  const app = await open("./App.tsx", { network: { ...network, ...extra } });
  await app.press("Use development API key");
  await app.press("Connect");
  await app.waitFor("Oats");
  await app.press("Settings");
  await app.press("Record type");
  // The type also names a navigation destination or the open type: take the list row.
  await app.press(`${type} >> nth=0`);
  return app;
}

test("product sheet saves toggles as 0 or 1 and numbers as numbers", async () => {
  let sent: any;
  const app = await openSettings(
    {
      [`GET ${server}/api/objects/shopping_locations`]: { body: [] },
      [`PUT ${server}/api/objects/products/1`]: (req: any) => {
        sent = JSON.parse(req.body ?? "{}");
        return { status: 204 };
      },
    },
    "Products",
  );
  await app.waitFor("Edit Oats");
  await app.press("Edit Oats");
  await app.press("Should not be frozen");
  await app.press("Treat opened as out of stock");
  await app.clear("Quick consume amount");
  await app.type("Quick consume amount", "2");
  await app.type("Calories per stock unit", "350");
  await app.press("Due date type");
  await app.press("Expiration date");
  await app.press("Save record");
  await app.waitFor("Record saved.");
  expect(sent.should_not_be_frozen).toBe(1);
  expect(sent.treat_opened_as_out_of_stock).toBe(0);
  expect(sent.active).toBe(1);
  expect(sent.quick_consume_amount).toBe(2);
  expect(sent.calories).toBe(350);
  expect(sent.due_type).toBe(2);
  expect(sent.qu_id_stock).toBe(1);
});

test("chore choices save their stored values", async () => {
  let sent: any;
  const app = await openSettings(
    {
      [`GET ${server}/api/objects/chores`]: { body: [] },
      [`GET ${server}/api/objects/users`]: { body: [] },
      [`POST ${server}/api/objects/chores`]: (req: any) => {
        sent = JSON.parse(req.body ?? "{}");
        return { body: { created_object_id: "1" } };
      },
    },
    "Chores",
  );
  await app.press("Add chore");
  await app.type("Chore name", "Vacuum");
  await app.press("Repeats");
  await app.press("Weekly");
  await app.press("Assignment");
  await app.press("Random");
  await app.press("Track the date only");
  await app.press("Save record");
  await app.waitFor("Record saved.");
  expect(sent.name).toBe("Vacuum");
  expect(sent.period_type).toBe("weekly");
  expect(sent.assignment_type).toBe("random");
  expect(sent.track_date_only).toBe(1);
  expect(sent.rollover).toBe(0);
  expect(sent.active).toBe(1);
});

test("meal plan sections can be created", async () => {
  let sections: any[] = [];
  const app = await openSettings(
    {
      [`GET ${server}/api/objects/meal_plan_sections`]: () => ({ body: sections }),
      [`POST ${server}/api/objects/meal_plan_sections`]: (req: any) => {
        sections = [{ ...JSON.parse(req.body ?? "{}"), id: 1 }];
        return { body: { created_object_id: "1" } };
      },
    },
    "Meal plan sections",
  );
  await app.press("Add meal plan section");
  await app.type("Section name", "Dinner");
  await app.clear("Sort number");
  await app.type("Sort number", "2");
  await app.type("Time info", "18:00");
  await app.press("Save record");
  await app.waitFor("Record saved.");
  expect(sections[0]).toMatchObject({ name: "Dinner", sort_number: 2, time_info: "18:00" });
  expect(app.texts()).toContain("Dinner");
});
