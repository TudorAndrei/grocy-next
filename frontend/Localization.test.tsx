import { beforeEach, expect, test } from "nsh/test";
import { Api } from "./api";
import { format, loadLocalization, t, tn } from "./i18n";
import { network, openSignedIn, server } from "./test-fixtures";

const german = {
  locale: "de",
  languages: ["de", "en"],
  catalog: {
    "plural-forms": "nplurals=2; plural=(n != 1);",
    messages: {
      "": {
        Stock: ["Vorrat"],
        Shopping: ["Einkauf"],
        Meals: ["Essen"],
        Chores: ["Aufgaben"],
        Settings: ["Einstellungen"],
        "%s day overdue": ["%s Tag überfällig", "%s Tage überfällig"],
        "%1$s per %2$s": ["%2$s pro %1$s"],
        de: ["Deutsch"],
        en: ["Englisch"],
      },
    },
  },
};
const english = {
  locale: "en",
  languages: ["de", "en"],
  catalog: { messages: { "": { de: ["German"], en: ["English"] } } },
};
/** Loads `catalog` as the app does: from the server's localization answer. */
async function install(catalog: unknown, locale = "de") {
  const realFetch = globalThis.fetch;
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ locale, catalog }), {
      headers: { "Content-Type": "application/json" },
    });
  try {
    await loadLocalization(new Api(server, "dev-key"));
  } finally {
    globalThis.fetch = realFetch;
  }
}
// Each test starts in English, whatever the test before it loaded.
beforeEach(() => install(null, "en"));
const russian =
  "nplurals=4; plural=(n%10==1 && n%100!=11 ? 0 : n%10>=2 && n%10<=4 && (n%100<12 || n%100>14) ? 1 : n%10==0 || (n%10>=5 && n%10<=9) || (n%100>=11 && n%100<=14)? 2 : 3);";

test("a missing key, a missing catalog and a bad catalog show the English text", async () => {
  expect(t("Stock")).toBe("Stock");
  await install({ messages: { "": { Stock: [""] } } });
  expect(t("Stock")).toBe("Stock");
  expect(t("constructor")).toBe("constructor");
  await install({ messages: "broken" });
  expect(t("Stock")).toBe("Stock");
});

test("placeholders are filled in order, by position, and left alone when no value exists", async () => {
  await install({ messages: { "": { "%1$s per %2$s": ["%2$s pro %1$s"] } } });
  expect(t("%1$s per %2$s", "Liter", "Packung")).toBe("Packung pro Liter");
  expect(t("%s of %s", 1, 2)).toBe("1 of 2");
  expect(t("%s of %s", 1)).toBe("1 of %s");
  expect(t("100%% sure")).toBe("100% sure");
  expect(format("%d items", [3])).toBe("3 items");
});

test("plural forms follow the catalog's rule and fall back to English rules", async () => {
  expect(tn("%s day", "%s days", 1, 1)).toBe("1 day");
  expect(tn("%s day", "%s days", 2, 2)).toBe("2 days");
  await install(
    {
      "plural-forms": russian,
      messages: {
        "": { "%s day": ["%s день", "%s дня", "%s дней", "%s дня"] },
      },
    },
    "ru",
  );
  expect([1, 2, 5, 11, 21, 22].map((n) => tn("%s day", "%s days", n, n))).toEqual([
    "1 день",
    "2 дня",
    "5 дней",
    "11 дней",
    "21 день",
    "22 дня",
  ]);
  // An untranslated plural, or a rule that cannot be read, keeps English.
  expect(tn("%s week", "%s weeks", 3, 3)).toBe("3 weeks");
  await install({
    "plural-forms": "plural=n.constructor",
    messages: { "": { "%s day": ["a", "b"] } },
  });
  expect(tn("%s day", "%s days", 5, 5)).toBe("5 days");
  await install({
    "plural-forms": "nplurals=1; plural=0;",
    messages: { "": { "%s day": ["%s Tag"] } },
  });
  expect(tn("%s day", "%s days", 7, 7)).toBe("7 Tag");
});

/** Connects with `localization` as the answer for the server's own language choice. */
const connect = (localization: unknown, settings: Record<string, string> = {}, extra = {}) =>
  openSignedIn({
    network: {
      ...network,
      [`GET ${server}/api/user/settings`]: { body: settings },
      [`GET ${server}/api/v2/localization`]: localization as any,
      [`GET ${server}/api/v2/localization?locale=de`]: { body: german },
      [`GET ${server}/api/v2/localization?locale=en`]: { body: english },
      [`GET ${server}/api/v2/shopping-lists`]: { body: [] },
      [`GET ${server}/api/calendar/ical/sharing-link`]: { body: { url: "" } },
      ...extra,
    },
  });

test("the navigation shows the saved language once it loads", async () => {
  const app = await connect({ body: english }, { locale: "de" });
  await app.waitFor("Vorrat");
  await app.waitFor("Einkauf");
  await app.waitFor("Aufgaben");
});

test("a server without translations keeps English", async () => {
  let failed = false;
  const app = await connect(() => {
    failed = true;
    return { status: 500, body: { detail: "boom" } };
  });
  await app.waitUntil(() => failed);
  // A step resolves once the app is quiet: after the failed answer took effect.
  await app.press("Shopping");
  expect(app.texts()).toContain("Shopping");
});

test("changing the language in Preferences saves it and re-renders the navigation", async () => {
  const writes: Record<string, unknown> = {};
  const app = await connect(
    { body: english },
    { locale: "en" },
    {
      [`PUT ${server}/api/user/settings/*`]: (req: any) => {
        writes[decodeURIComponent(req.url.split("/").pop())] = JSON.parse(req.body ?? "{}").value;
        return { status: 204 };
      },
    },
  );
  await app.press("Settings");
  await app.press("Preferences");
  await app.waitFor("Save preferences");
  await app.waitUntil(() => app.value("Stock due soon (days)") !== undefined);
  await app.press("Language");
  await app.press("German");
  await app.press("Save preferences");
  await app.waitFor("Vorrat");
  await app.waitFor("Einkauf");
  expect(writes.locale).toBe("de");
});

test("record type nouns are translated inside translated sentences", async () => {
  const app = await connect({
    body: {
      locale: "de",
      languages: ["de"],
      catalog: {
        messages: {
          "": { "Add %s": ["%s hinzufügen"], location: ["Ort"], Locations: ["Orte"] },
        },
      },
    },
  });
  await app.press("Settings");
  await app.press("Record type");
  await app.press("Orte >> nth=0");
  await app.waitFor("Ort hinzufügen");
});
