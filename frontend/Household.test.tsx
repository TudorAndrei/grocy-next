import { expect, open, test } from "nsh/test";
import { network, server } from "./test-fixtures";

const chores = [
  {
    chore_id: 2,
    name: "Clean fridge",
    next_estimated_execution_time: "2030-01-01 09:00:00",
    next_execution_assigned_to_user_id: 1,
  },
  { chore_id: 3, name: "Wash windows", next_estimated_execution_time: null },
];
const household = {
  [`GET ${server}/api/v2/tasks/overview*`]: { body: { rows: [] } },
  [`GET ${server}/api/v2/chores/overview`]: {
    body: { rows: chores, users: [{ id: 1, display_name: "Sam Lee" }] },
  },
  [`GET ${server}/api/v2/batteries/overview`]: { body: { rows: [] } },
};

async function openChores(extra: Record<string, any>) {
  const app = await open("./App.tsx", { network: { ...network, ...household, ...extra } });
  await app.press("Use development API key");
  await app.press("Connect");
  await app.waitFor("Oats");
  await app.press("Chores");
  await app.waitFor("Clean fridge");
  return app;
}

test("chores show their assignee, skip a turn, and recalculate assignments", async () => {
  const executions: unknown[] = [],
    calculations: unknown[] = [];
  const app = await openChores({
    [`POST ${server}/api/chores/2/execute`]: (req: any) => {
      executions.push(JSON.parse(req.body ?? "{}"));
      return { body: { id: 11 } };
    },
    [`POST ${server}/api/chores/executions/calculate-next-assignments`]: (req: any) => {
      calculations.push(JSON.parse(req.body ?? "{}"));
      return { status: 204 };
    },
  });
  expect(app.texts()).toContain("Sam Lee");
  await app.press("Recalculate assignments");
  await app.waitFor("Assignments recalculated.");
  expect(calculations).toEqual([{}]);

  await app.press("Options for Clean fridge");
  await app.waitFor("Assigned to Sam Lee.");
  await app.press("Recalculate assignment");
  await app.waitUntil(() => calculations.length === 2);
  expect(calculations[1]).toEqual({ chore_id: 2 });
  await app.press("Skip this time");
  await app.waitUntil(() => executions.length === 1);
  expect(executions[0]).toEqual({ skipped: true });
});

test("a chore is merged into another only after confirmation", async () => {
  const merges: string[] = [];
  const app = await openChores({
    [`POST ${server}/api/chores/*/merge/*`]: (req: any) => {
      merges.push(req.url.slice(server.length));
      return { status: 204 };
    },
  });
  await app.press("Options for Wash windows");
  await app.press("Merge into");
  await app.press("Clean fridge");
  await app.press("Merge chore");
  await app.waitFor("Confirm merge");
  await app.press("Keep both");
  expect(merges).toEqual([]);
  await app.press("Merge chore");
  await app.press("Confirm merge");
  await app.waitFor("Chores merged.");
  expect(merges).toEqual(["/api/chores/2/merge/3"]);
});

test("the track button follows the swap preference", async () => {
  const bodies: unknown[] = [];
  const app = await openChores({
    [`GET ${server}/api/user/settings`]: {
      body: { chores_overview_swap_tracking_buttons: "1", chores_due_soon_days: "5" },
    },
    [`POST ${server}/api/chores/2/execute`]: (req: any) => {
      bodies.push(JSON.parse(req.body ?? "{}"));
      return { body: { id: 12 } };
    },
  });
  await app.press("Complete Clean fridge");
  await app.waitUntil(() => bodies.length === 1);
  expect(bodies[0]).toEqual({ tracked_time: "2030-01-01 09:00:00" });
  await app.press("Options for Clean fridge");
  await app.press("Track now");
  await app.waitUntil(() => bodies.length === 2);
  expect(bodies[1]).toEqual({});
});

test("the chore sheet downloads the chore's Grocycode", async () => {
  const app = await openChores({});
  await app.press("Options for Clean fridge");
  await app.press("Download Grocycode");
  await app.waitFor("Grocycode opened.");
  expect(app.openedUrls()).toEqual([
    `${server}/api/v2/chores/2/grocycode?download=true&download_token=test-token`,
  ]);
});
