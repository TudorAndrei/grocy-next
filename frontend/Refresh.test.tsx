import { expect, open, test } from "nsh/test";
import { network, server } from "./test-fixtures";

test("the screen reloads when the server's change time moves, and stops after disconnect", async () => {
  let amount = 3,
    changed = "2030-01-01 10:00:00",
    polls = 0;
  const app = await open("./App.tsx", {
    clock: {},
    network: {
      ...network,
      [`GET ${server}/api/system/db-changed-time`]: () => {
        polls++;
        return { body: { changed_time: changed } };
      },
      [`GET ${server}/api/v2/stock/overview`]: () => ({
        body: {
          rows: [
            {
              product_id: 1,
              product_name: "Oats",
              amount,
              unit_label: "packs",
              location_names: [],
            },
          ],
        },
      }),
    },
  });
  await app.press("Use development API key");
  await app.press("Connect");
  await app.waitFor("3 packs");
  await app.wait(31000);
  expect(app.texts()).toContain("3 packs");
  amount = 5;
  changed = "2030-01-01 10:05:00";
  await app.wait(31000);
  await app.waitFor("5 packs");
  await app.press("Settings");
  await app.press("Disconnect");
  const seen = polls;
  await app.wait(90000);
  expect(polls).toBe(seen);
});
