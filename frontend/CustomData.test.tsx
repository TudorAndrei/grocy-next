import { expect, test } from "nsh/test";
import { network, openSignedIn, server, waitForPanelClosed } from "./test-fixtures";

const types = [
  "checkbox",
  "date",
  "datetime",
  "number-integral",
  "number-decimal",
  "number-currency",
  "file",
  "image",
  "link",
  "link-with-title",
  "preset-checklist",
  "preset-list",
  "text-single-line",
  "text-multi-line",
];

/** A small household: one custom entity with a text, a number and a checkbox field. */
function household() {
  const entities = [
    {
      id: 1,
      name: "warranties",
      caption: "Warranties",
      show_in_sidebar_menu: 1,
    },
  ];
  const fields = [
    {
      id: 1,
      entity: "userentity-warranties",
      name: "item",
      caption: "Item",
      type: "text-single-line",
      input_required: 1,
      show_as_column_in_tables: 1,
      sort_number: 0,
    },
    {
      id: 2,
      entity: "userentity-warranties",
      name: "years",
      caption: "Years",
      type: "number-integral",
      input_required: 0,
      show_as_column_in_tables: 0,
      sort_number: 1,
    },
    {
      id: 3,
      entity: "products",
      name: "organic",
      caption: "Organic",
      type: "checkbox",
      input_required: 0,
      show_as_column_in_tables: 0,
      sort_number: 0,
    },
  ];
  const rows: {
    id: number;
    userentity_id: number;
    values: Record<string, string>;
  }[] = [{ id: 7, userentity_id: 1, values: { item: "Kettle", years: "2" } }];
  return { entities, fields, rows };
}

/** Connects and opens Settings › Custom data. */
const openCustomData = (options: { network: Record<string, any> }) =>
  openSignedIn({
    network: { ...network, ...options.network },
    screen: ["Settings", "Custom data"],
  });

function routes(data: ReturnType<typeof household>, extra: Record<string, any> = {}) {
  return {
    [`GET ${server}/api/v2/custom-data/catalog`]: () => ({
      body: {
        entities: [
          "batteries",
          "chores",
          "products",
          ...data.entities.map((e) => `userentity-${e.name}`),
        ],
        field_types: types,
      },
    }),
    [`GET ${server}/api/objects/userentities`]: () => ({ body: data.entities }),
    [`GET ${server}/api/v2/custom-data/fields`]: () => ({ body: data.fields }),
    [`GET ${server}/api/v2/custom-data/userobjects/warranties`]: () => ({
      body: {
        userentity: data.entities[0],
        fields: data.fields.filter((f) => f.entity === "userentity-warranties"),
        rows: data.rows,
      },
    }),
    ...extra,
  };
}

test("records list their values, and a new record keeps its id when its values are rejected", async () => {
  const data = household();
  let puts = 0;
  const app = await openCustomData({
    network: routes(data, {
      [`POST ${server}/api/objects/userobjects`]: (req: any) => {
        expect(JSON.parse(req.body ?? "{}")).toEqual({ userentity_id: 1 });
        data.rows.push({ id: 8, userentity_id: 1, values: {} });
        return { body: { created_object_id: "8" } };
      },
      [`PUT ${server}/api/userfields/userentity-warranties/8`]: (req: any) => {
        if (++puts === 1) return { status: 400, body: { message: "Value was not saved" } };
        data.rows[1].values = JSON.parse(req.body ?? "{}");
        return { status: 204 };
      },
    }),
  });
  await app.waitFor("Kettle");
  expect(app.texts()).toContain("Years: 2");
  await app.press("Add record");
  await app.press("Save record");
  await app.waitFor("Item is required.");
  await app.type("Item", "Toaster");
  await app.type("Years (optional)", "1.5");
  await app.press("Save record");
  await app.waitFor("Years must be a whole number.");
  await app.clear("Years (optional)");
  await app.type("Years (optional)", "3");
  await app.press("Save record");
  await app.waitFor("Value was not saved");
  await app.press("Save record");
  await app.waitFor("Record saved.");
  expect(puts).toBe(2);
  expect(data.rows.length).toBe(2);
  expect(app.texts()).toContain("Toaster");
  expect(app.texts()).toContain("Years: 3");
});

test("fields are grouped by the record type they extend and can be added and deleted", async () => {
  const data = household();
  let posted: any = null;
  const app = await openCustomData({
    network: routes(data, {
      [`POST ${server}/api/objects/userfields`]: (req: any) => {
        posted = JSON.parse(req.body ?? "{}");
        data.fields.push({ id: 4, ...posted });
        return { body: { created_object_id: "4" } };
      },
      [`DELETE ${server}/api/objects/userfields/3`]: () => {
        data.fields.splice(
          data.fields.findIndex((f) => f.id === 3),
          1,
        );
        return { status: 204 };
      },
    }),
  });
  await app.waitFor("Kettle");
  await app.press("Fields");
  await app.waitFor("Organic");
  expect(app.texts()).toContain("Products");
  expect(app.texts()).toContain("item · Single-line text · Required · Column");
  await app.press("Add field");
  await app.type("Display name", "Shelf");
  await app.type("Name", "shelf life");
  await app.press("Save field");
  await app.waitFor("Choose the record type this field extends.");
  await app.press("label:Extends");
  await app.press("text:Warranties");
  await app.press("Save field");
  await app.waitFor("Use only letters, digits and underscores in the name.");
  await app.clear("Name");
  await app.type("Name", "shelf");
  await app.press("Save field");
  await waitForPanelClosed(app, "Field saved.");
  expect(posted).toMatchObject({
    entity: "userentity-warranties",
    name: "shelf",
    caption: "Shelf",
    type: "text-single-line",
    input_required: 0,
  });
  expect(app.texts()).toContain("Shelf");
  await app.press("Delete Organic");
  await app.waitFor("Delete Organic? Its saved values are removed too. This cannot be undone.");
  await app.press("Confirm delete");
  await app.waitFor("Field deleted.");
  expect(app.texts()).not.toContain("Organic");
});

test("entities are created, and their deletion can be cancelled", async () => {
  const data = household();
  let deleted = 0;
  const app = await openCustomData({
    network: routes(data, {
      [`DELETE ${server}/api/objects/userentities/*`]: () => {
        deleted++;
        return { status: 204 };
      },
      [`POST ${server}/api/objects/userentities`]: (req: any) => {
        const body = JSON.parse(req.body ?? "{}");
        expect(body).toMatchObject({
          name: "plants",
          caption: "Plants",
          show_in_sidebar_menu: 1,
        });
        data.entities.push({ id: 2, ...body });
        return { body: { created_object_id: "2" } };
      },
    }),
  });
  await app.waitFor("Kettle");
  await app.press("Entities");
  await app.waitFor("warranties · 2 fields");
  await app.press("Add entity");
  await app.type("Display name", "Plants");
  await app.type("Name", "plants");
  await app.press("Save entity");
  await waitForPanelClosed(app, "Entity saved.");
  expect(app.texts()).toContain("plants · 0 fields");
  await app.press("Delete Warranties");
  await app.waitFor("Delete Warranties? This cannot be undone.");
  await app.press("Keep entity");
  expect(app.texts()).not.toContain("Confirm delete");
  expect(app.texts()).toContain("Warranties");
  expect(deleted).toBe(0);
});
