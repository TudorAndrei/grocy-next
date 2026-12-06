import { expect, test } from "nsh/test";
import { network, openSignedIn, server } from "./test-fixtures";

/** Connects and opens Settings › `type` (its list row: the name may also be a destination). */
const openRecordType = (extra: Record<string, unknown>, type: string) =>
  openSignedIn({
    network: { ...network, ...extra },
    screen: ["Settings", "Record type", `${type} >> nth=0`],
  });

test("product sheet saves toggles as 0 or 1 and numbers as numbers", async () => {
  let sent: any;
  const app = await openRecordType(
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

test("meal plan sections can be created", async () => {
  let sections: any[] = [];
  const app = await openRecordType(
    {
      [`GET ${server}/api/objects/meal_plan_sections`]: () => ({
        body: sections,
      }),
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
  expect(sections[0]).toMatchObject({
    name: "Dinner",
    sort_number: 2,
    time_info: "18:00",
  });
  expect(app.texts()).toContain("Dinner");
});
