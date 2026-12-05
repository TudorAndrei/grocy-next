import { expect, open, test } from "nsh/test";
import { network, server } from "./test-fixtures";

type Item = { id: number; product_id: number; amount: number; qu_id: number; done: number };

/** A server whose list reacts to the legacy shopping actions the way the real one does. */
function shoppingNetwork(items: Item[], posts: { path: string; body: any }[]) {
  const record = (path: string) => (req: { body?: string | null }) => {
    posts.push({ path, body: JSON.parse(req.body ?? "{}") });
    return { status: 204 };
  };
  return {
    ...network,
    [`GET ${server}/api/v2/shopping-lists`]: { body: [{ id: 3, name: "Weekly" }] },
    [`GET ${server}/api/v2/shopping-lists/3`]: () => ({ body: { items } }),
    [`POST ${server}/api/stock/shoppinglist/add-overdue-products`]: record("add-overdue-products"),
    [`POST ${server}/api/stock/shoppinglist/add-expired-products`]: record("add-expired-products"),
    [`POST ${server}/api/stock/shoppinglist/remove-product`]: (req: { body?: string | null }) => {
      const body = JSON.parse(req.body ?? "{}");
      posts.push({ path: "remove-product", body });
      const item = items.find((i) => i.product_id === body.product_id);
      if (item) item.amount -= body.product_amount;
      if (item && item.amount <= 0) items.splice(items.indexOf(item), 1);
      return { status: 204 };
    },
    [`POST ${server}/api/stock/shoppinglist/clear`]: (req: { body?: string | null }) => {
      const body = JSON.parse(req.body ?? "{}");
      posts.push({ path: "clear", body });
      const keep = body.done_only ? items.filter((i) => !i.done) : [];
      items.splice(0, items.length, ...keep);
      return { status: 204 };
    },
  };
}
const connect = async (app: Awaited<ReturnType<typeof open>>) => {
  await app.press("Use development API key");
  await app.press("Connect");
  await app.waitFor("Oats");
  await app.press("Shopping");
};

test("overdue and expired products are added to the chosen list", async () => {
  const posts: { path: string; body: any }[] = [];
  const app = await open("./App.tsx", { network: shoppingNetwork([], posts) });
  await connect(app);
  await app.waitUntil(() => app.enabled("Add overdue products"));
  await app.press("Add overdue products");
  await app.waitFor("Overdue products added.");
  await app.press("Add expired products");
  await app.waitFor("Expired products added.");
  expect(posts).toEqual([
    { path: "add-overdue-products", body: { list_id: 3 } },
    { path: "add-expired-products", body: { list_id: 3 } },
  ]);
});

test("an amount comes off a product and the item leaves the list when nothing is left", async () => {
  const posts: { path: string; body: any }[] = [];
  const items = [{ id: 1, product_id: 1, amount: 3, qu_id: 1, done: 0 }];
  const app = await open("./App.tsx", { network: shoppingNetwork(items, posts) });
  await connect(app);
  await app.waitFor("3 packs");
  await app.press("Reduce or clear list");
  await app.press("Product on this list");
  await app.press("Oats >> nth=0");
  await app.clear("Amount to remove (whole number)");
  await app.type("Amount to remove (whole number)", "2");
  await app.press("Remove amount");
  await app.waitFor("Amount removed.");
  expect(posts).toEqual([
    { path: "remove-product", body: { list_id: 3, product_id: 1, product_amount: 2 } },
  ]);
  await app.press("Close");
  expect(app.texts()).toContain("1 packs");
});

test("clearing checked items asks first and keeps the rest, then the whole list clears", async () => {
  const posts: { path: string; body: any }[] = [];
  const items = [
    { id: 1, product_id: 1, amount: 3, qu_id: 1, done: 1 },
    { id: 2, product_id: 2, amount: 1, qu_id: 2, done: 0 },
  ];
  const app = await open("./App.tsx", { network: shoppingNetwork(items, posts) });
  await connect(app);
  await app.waitFor("3 packs");
  await app.press("Reduce or clear list");
  await app.press("Clear checked items");
  await app.waitFor(
    "Remove the 1 checked item from Weekly? Stock stays the same. Use Put away first to book them into stock.",
  );
  expect(posts).toEqual([]);
  await app.press("Keep items");
  expect(posts).toEqual([]);
  await app.press("Clear checked items");
  await app.press("Confirm clear checked items");
  await app.waitFor("Checked items cleared.");
  expect(posts).toEqual([{ path: "clear", body: { list_id: 3, done_only: true } }]);
  expect(app.texts()).toContain("1 litres");
  expect(app.texts()).not.toContain("3 packs");

  await app.press("Reduce or clear list");
  await app.press("Clear whole list");
  await app.press("Confirm clear list");
  await app.waitFor("List cleared.");
  expect(posts[1]).toEqual({ path: "clear", body: { list_id: 3, done_only: false } });
  await app.waitFor("Your list is clear.");
});
