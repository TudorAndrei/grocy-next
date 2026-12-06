import { expect, test, type OpenOptions } from "nsh/test";
import { network, openSignedIn, server, waitForPanelClosed } from "./test-fixtures";

type Stubs = OpenOptions["network"];

const admin = {
  id: 1,
  username: "admin",
  first_name: "",
  last_name: "",
  display_name: "admin",
  picture_file_name: null,
};
const sam = {
  id: 2,
  username: "sam",
  first_name: "Sam",
  last_name: "Lee",
  display_name: "Sam Lee",
  picture_file_name: "sam.jpg",
};

/** Connects and opens Settings › Users and keys. */
const openAccess = (stubs: Stubs) =>
  openSignedIn({
    network: {
      ...network,
      [`GET ${server}/api/user`]: { body: [admin] },
      ...(stubs as object),
    },
    screen: ["Settings", "Users and keys"],
  });

test("add a user, edit them without changing the password, then cancel deletion", async () => {
  let users: Record<string, unknown>[] = [admin];
  let created: Record<string, unknown> = {},
    edited: Record<string, unknown> = {},
    deleted = 0;
  const app = await openAccess({
    [`GET ${server}/api/users`]: () => ({ body: users }),
    [`POST ${server}/api/users`]: (req) => {
      created = JSON.parse(req.body ?? "{}");
      users = [admin, { ...sam, ...created, display_name: "Sam Lee" }];
      return { status: 204 };
    },
    [`PUT ${server}/api/users/2`]: (req) => {
      edited = JSON.parse(req.body ?? "{}");
      users = [admin, { ...sam, ...edited, display_name: "Samuel Lee" }];
      return { status: 204 };
    },
    [`DELETE ${server}/api/users/2`]: () => {
      deleted++;
      return { status: 204 };
    },
  });
  await app.waitFor("admin · You");
  expect(app.shows("Delete admin")).toBe(false);
  await app.press("Add user");
  await app.type("Username", "sam");
  await app.press("Create user");
  await app.waitFor("Password is required.");
  await app.type("First name", "Sam");
  await app.type("Last name", "Lee");
  await app.type("Password", "secret");
  await app.press("Create user");
  await waitForPanelClosed(app, "User added.");
  expect(created).toEqual({
    username: "sam",
    first_name: "Sam",
    last_name: "Lee",
    password: "secret",
  });
  await app.press("Edit Sam Lee");
  expect(app.value("Username")).toBe("sam");
  await app.clear("First name");
  await app.type("First name", "Samuel");
  await app.press("Save user");
  await waitForPanelClosed(app, "User saved.");
  expect(edited).toEqual({
    username: "sam",
    first_name: "Samuel",
    last_name: "Lee",
    password: "",
    picture_file_name: "sam.jpg",
  });
  await app.press("Delete Samuel Lee");
  await app.waitFor("Delete Samuel Lee? Their API keys stop working. This cannot be undone.");
  await app.press("Keep user");
  expect(app.texts()).not.toContain("Confirm delete");
  expect(app.texts()).toContain("Samuel Lee");
  expect(deleted).toBe(0);
});

test("permissions save only the chosen grants, not the ones they include", async () => {
  let saved: unknown = null;
  const app = await openAccess({
    [`GET ${server}/api/users`]: { body: [admin, sam] },
    [`GET ${server}/api/v2/users/2/permissions-context`]: {
      body: {
        user: sam,
        current_user_id: 1,
        permissions: [
          {
            permission_id: 1,
            permission_name: "ADMIN",
            parent: null,
            has_permission: 0,
          },
          {
            permission_id: 7,
            permission_name: "STOCK",
            parent: 1,
            has_permission: 1,
          },
          {
            permission_id: 15,
            permission_name: "STOCK_PURCHASE",
            parent: 7,
            has_permission: 1,
          },
          {
            permission_id: 8,
            permission_name: "SHOPPINGLIST",
            parent: 1,
            has_permission: 0,
          },
          {
            permission_id: 21,
            permission_name: "SHOPPINGLIST_ITEMS_ADD",
            parent: 8,
            has_permission: 0,
          },
        ],
      },
    },
    [`PUT ${server}/api/users/2/permissions`]: (req) => {
      saved = JSON.parse(req.body ?? "{}");
      return { status: 204 };
    },
  });
  await app.press("Permissions for Sam Lee");
  await app.waitFor("Full access (administrator)");
  // Purchase comes with Stock, so it cannot be turned off on its own.
  expect(app.enabled("Purchase")).toBe(false);
  await app.press("Add items");
  await app.press("Shopping lists");
  expect(app.enabled("Add items")).toBe(false);
  await app.press("Save permissions");
  await app.waitFor("Permissions saved for Sam Lee.");
  expect(saved).toEqual({ permissions: [7, 8] });
});

test("create an API key, copy it once, and refuse to delete the key in use", async () => {
  let keys: Record<string, unknown>[] = [
    {
      id: 1,
      user_id: 1,
      description: "This browser",
      expires: "2999-12-31T23:59:59",
    },
  ];
  let body: Record<string, unknown> = {};
  const app = await openAccess({
    [`GET ${server}/api/users`]: { body: [admin, sam] },
    [`GET ${server}/api/v2/api-keys`]: () => ({ body: keys }),
    [`POST ${server}/api/v2/api-keys`]: (req) => {
      body = JSON.parse(req.body ?? "{}");
      keys = [...keys, { id: 2, user_id: 2, description: "Kitchen tablet", expires: null }];
      return { body: { id: 2, api_key: "k3y-value", user_id: 2 } };
    },
    [`DELETE ${server}/api/v2/api-keys/1`]: {
      status: 400,
      body: {
        error_message: "Cannot delete the API key used for this request",
      },
    },
  });
  await app.press("API keys");
  await app.waitFor("admin · Never expires");
  await app.press("New key");
  await app.waitUntil(() => app.enabled("Belongs to"));
  await app.press("Belongs to");
  await app.press("Sam Lee");
  await app.type("Description", "Kitchen tablet");
  await app.press("Create key");
  await app.waitFor("Copy this key now. It will not be shown again.");
  expect(body).toEqual({ user_id: 2, description: "Kitchen tablet" });
  expect(app.texts()).toContain("k3y-value");
  await app.press("Copy key");
  await app.waitFor("Key copied.");
  expect(app.clipboard()).toBe("k3y-value");
  await app.press("Done");
  await waitForPanelClosed(app, "Sam Lee · Never expires");
  expect(app.texts()).not.toContain("k3y-value");
  await app.press("Delete This browser");
  await app.press("Confirm delete");
  await app.waitFor("Cannot delete the API key used for this request");
  expect(app.texts()).toContain("This browser");
});

test("an API key can expire on a chosen date", async () => {
  const bodies: Record<string, unknown>[] = [];
  const app = await openAccess({
    [`GET ${server}/api/users`]: { body: [admin, sam] },
    [`GET ${server}/api/v2/api-keys`]: { body: [] },
    [`POST ${server}/api/v2/api-keys`]: (req) => {
      bodies.push(JSON.parse(req.body ?? "{}"));
      return { body: { id: 3, api_key: "dated-key", user_id: 1 } };
    },
  });
  const date = new Date();
  date.setDate(date.getDate() + 30);
  const expected = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
  await app.press("API keys");
  await app.press("New key");
  await app.waitUntil(() => app.enabled("Create key"));
  await app.press("In 30 days");
  await app.press("Create key");
  await app.waitFor("Copy this key now. It will not be shown again.");
  expect(bodies).toEqual([{ user_id: 1, description: null, expires: `${expected}T23:59:59` }]);
});
