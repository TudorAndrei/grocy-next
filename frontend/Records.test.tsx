import { expect, open, test } from "nsh/test";
import { network, server } from "./test-fixtures";

async function openSettings(extra: Record<string, unknown>, type: string) {
  const app = await open("./App.tsx", { network: { ...network, ...extra } });
  await app.press("Use development API key");
  await app.press("Connect");
  await app.waitFor("Oats");
  await app.press("Settings");
  await app.press("Record type");
  await app.press(`${type} >> nth=0`);
  return app;
}

const users = [
  { id: 1, username: "admin", display_name: "Admin" },
  { id: 3, username: "sam", display_name: "Sam" },
];

test("chore assignment picks users and the weekly period picks weekdays", async () => {
  let sent: any;
  const app = await openSettings(
    {
      [`GET ${server}/api/objects/chores`]: { body: [] },
      [`GET ${server}/api/users`]: { body: users },
      [`POST ${server}/api/objects/chores`]: (req: any) => {
        sent = JSON.parse(req.body ?? "{}");
        return { body: { created_object_id: "1" } };
      },
    },
    "Chores",
  );
  await app.press("Add chore");
  expect(app.texts()).not.toContain("Assigned users");
  expect(app.texts()).not.toContain("Monday");
  await app.type("Chore name", "Vacuum");
  await app.press("Repeats");
  await app.press("Weekly");
  await app.press("Friday");
  await app.press("Monday");
  await app.press("Assignment");
  await app.press("Random");
  await app.waitFor("Assigned users");
  await app.press("Sam");
  await app.press("Admin");
  await app.press("Save record");
  await app.waitFor("Record saved.");
  expect(sent.period_config).toBe("monday,friday");
  expect(sent.assignment_config).toBe("1,3");
});

test("settings that do not apply are cleared when a chore is saved", async () => {
  let sent: any;
  const app = await openSettings(
    {
      [`GET ${server}/api/objects/chores`]: {
        body: [
          {
            id: 4,
            name: "Dust",
            period_type: "daily",
            period_config: "sunday",
            assignment_type: "no-assignment",
            assignment_config: "1,3",
          },
        ],
      },
      [`GET ${server}/api/users`]: { body: users },
      [`PUT ${server}/api/objects/chores/4`]: (req: any) => {
        sent = JSON.parse(req.body ?? "{}");
        return { status: 204 };
      },
    },
    "Chores",
  );
  await app.press("Edit Dust");
  expect(app.texts()).not.toContain("Assigned users");
  await app.press("Save record");
  await app.waitFor("Record saved.");
  expect(sent.assignment_config).toBe(null);
  expect(sent.period_config).toBe(null);
});

test("a user's picture is added, replaced and removed in the user picture group", async () => {
  const uploads: string[] = [],
    deleted: string[] = [],
    saved: any[] = [];
  const sam = {
    id: 2,
    username: "sam",
    first_name: "Sam",
    last_name: "Lee",
    display_name: "Sam Lee",
    picture_file_name: null,
  };
  const app = await open("./App.tsx", {
    network: {
      ...network,
      [`GET ${server}/api/user`]: { body: [{ ...sam, id: 1 }] },
      [`GET ${server}/api/users`]: { body: [sam] },
      [`PUT ${server}/api/files/userpictures/*`]: (req: any) => {
        uploads.push(atob(req.url.split("/").pop()!));
        return { status: 204 };
      },
      [`GET ${server}/api/files/userpictures/*`]: {
        headers: { "content-type": "image/png" },
        body: "png",
      },
      [`DELETE ${server}/api/files/userpictures/*`]: (req: any) => {
        deleted.push(atob(req.url.split("/").pop()!));
        return { status: 204 };
      },
      [`PUT ${server}/api/users/2`]: (req: any) => {
        saved.push(JSON.parse(req.body ?? "{}"));
        return { status: 204 };
      },
    },
  });
  app.onPick(() => [{ name: "sam.png", type: "image/png", data: new Uint8Array([1, 2, 3]) }]);
  await app.press("Use development API key");
  await app.press("Connect");
  await app.waitFor("Oats");
  await app.press("Settings");
  await app.press("Users and keys");
  await app.press("Edit Sam Lee");
  await app.press("Add picture");
  await app.waitFor("Picture saved.");
  expect(uploads.length).toBe(1);
  expect(saved[0].picture_file_name).toBe(uploads[0]);
  expect(saved[0].username).toBe("sam");
  expect(saved[0].password).toBe("");
  await app.press("Replace picture");
  await app.waitFor("Picture saved.");
  expect(deleted).toEqual([uploads[0]]);
  expect(saved[1].picture_file_name).toBe(uploads[1]);
  await app.press("Remove picture");
  await app.press("Confirm removal");
  await app.waitFor("Picture removed.");
  expect(saved[2].picture_file_name).toBe(null);
});

const b64 = (text: string) => btoa(text);

test("an image field uploads to user pictures, shows a thumbnail, and is saved as Grocy stores it", async () => {
  const uploads: string[] = [],
    deleted: string[] = [];
  let body: any;
  const field = {
    id: 1,
    entity: "userentity-plants",
    name: "photo",
    caption: "Photo",
    type: "image",
    input_required: 0,
    sort_number: 0,
  };
  const old = `${b64("old.png")}_${b64("Old shot.png")}`;
  const custom = await open("./App.tsx", {
    network: {
      ...network,
      [`GET ${server}/api/v2/custom-data/catalog`]: {
        body: { entities: ["userentity-plants"], field_types: ["image", "file"] },
      },
      [`GET ${server}/api/objects/userentities`]: {
        body: [{ id: 1, name: "plants", caption: "Plants" }],
      },
      [`GET ${server}/api/v2/custom-data/fields`]: { body: [field] },
      [`GET ${server}/api/v2/custom-data/userobjects/plants`]: {
        body: {
          userentity: { id: 1, name: "plants", caption: "Plants" },
          fields: [field],
          rows: [{ id: 5, userentity_id: 1, values: { photo: old } }],
        },
      },
      [`PUT ${server}/api/files/userpictures/*`]: (req: any) => {
        uploads.push(atob(req.url.split("/").pop()!));
        return { status: 204 };
      },
      [`GET ${server}/api/files/userpictures/*`]: (req: any) => {
        expect(req.url).toContain("force_serve_as=picture");
        return { headers: { "content-type": "image/png" }, body: "png" };
      },
      [`DELETE ${server}/api/files/userpictures/*`]: (req: any) => {
        deleted.push(atob(req.url.split("/").pop()!));
        return { status: 204 };
      },
      [`PUT ${server}/api/userfields/userentity-plants/5`]: (req: any) => {
        body = JSON.parse(req.body ?? "{}");
        return { status: 204 };
      },
    },
  });
  custom.onPick(() => [{ name: "fern.png", type: "image/png", data: new Uint8Array([1, 2, 3]) }]);
  await custom.press("Use development API key");
  await custom.press("Connect");
  await custom.waitFor("Oats");
  await custom.press("Settings");
  await custom.press("Custom data");
  await custom.waitFor("Old shot.png");
  await custom.press("Edit Old shot.png");
  await custom.waitFor("Photo (optional) image");
  await custom.press("Replace image: Photo (optional)");
  await custom.waitFor("fern.png");
  expect(uploads.length).toBe(1);
  expect(deleted).toEqual([]);
  await custom.press("Save record");
  await custom.waitFor("Record saved.");
  expect(body.photo).toBe(`${b64(uploads[0])}_${b64("fern.png")}`);
  expect(deleted).toEqual([atob(old.split("_")[0])]);
});

test("a file field is removed from the record and its file is deleted after the save", async () => {
  const deleted: string[] = [];
  let body: any;
  const field = {
    id: 1,
    entity: "userentity-plants",
    name: "manual",
    caption: "Manual",
    type: "file",
    input_required: 0,
    sort_number: 0,
  };
  const value = `${b64("abc_manual.pdf")}_${b64("Care guide.pdf")}`;
  const app = await open("./App.tsx", {
    network: {
      ...network,
      [`GET ${server}/api/v2/custom-data/catalog`]: {
        body: { entities: ["userentity-plants"], field_types: ["file"] },
      },
      [`GET ${server}/api/objects/userentities`]: {
        body: [{ id: 1, name: "plants", caption: "Plants" }],
      },
      [`GET ${server}/api/v2/custom-data/fields`]: { body: [field] },
      [`GET ${server}/api/v2/custom-data/userobjects/plants`]: {
        body: {
          userentity: { id: 1, name: "plants", caption: "Plants" },
          fields: [field],
          rows: [{ id: 5, userentity_id: 1, values: { manual: value } }],
        },
      },
      [`DELETE ${server}/api/files/userfiles/*`]: (req: any) => {
        deleted.push(atob(req.url.split("/").pop()!));
        return { status: 204 };
      },
      [`PUT ${server}/api/userfields/userentity-plants/5`]: (req: any) => {
        body = JSON.parse(req.body ?? "{}");
        return { status: 204 };
      },
    },
  });
  await app.press("Use development API key");
  await app.press("Connect");
  await app.waitFor("Oats");
  await app.press("Settings");
  await app.press("Custom data");
  await app.waitFor("Care guide.pdf");
  await app.press("Edit Care guide.pdf");
  await app.press("Open Manual (optional)");
  await app.waitUntil(() => app.openedUrls().length === 1);
  expect(app.openedUrls()).toEqual([
    `${server}/api/files/userfiles/${b64("abc_manual.pdf")}?download_token=test-token`,
  ]);
  await app.press("Remove file: Manual (optional)");
  expect(deleted).toEqual([]);
  await app.press("Save record");
  await app.waitFor("Record saved.");
  expect(body.manual).toBe("");
  expect(deleted).toEqual(["abc_manual.pdf"]);
});
