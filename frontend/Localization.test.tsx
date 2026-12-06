import { expect, open, test } from "nsh/test";
import type { Api } from "./api";
import { format, loadLocalization, t, tn } from "./i18n";
import { network, server } from "./test-fixtures";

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
/** Installs `catalog` the way the app does: as the server's localization answer. */
const install = (catalog: unknown, locale = "de") =>
  loadLocalization({ v2: async () => ({ locale, catalog }) } as unknown as Api);
const reset = () => install(null, "en");
const russian =
  "nplurals=4; plural=(n%10==1 && n%100!=11 ? 0 : n%10>=2 && n%10<=4 && (n%100<12 || n%100>14) ? 1 : n%10==0 || (n%10>=5 && n%10<=9) || (n%100>=11 && n%100<=14)? 2 : 3);";

test("a missing key, a missing catalog and a bad catalog show the English text", async () => {
  await reset();
  expect(t("Stock")).toBe("Stock");
  await install({ messages: { "": { Stock: [""] } } });
  expect(t("Stock")).toBe("Stock");
  expect(t("constructor")).toBe("constructor");
  await install({ messages: "broken" });
  expect(t("Stock")).toBe("Stock");
  await reset();
});

test("placeholders are filled in order, by position, and left alone when no value exists", async () => {
  await install({ messages: { "": { "%1$s per %2$s": ["%2$s pro %1$s"] } } });
  expect(t("%1$s per %2$s", "Liter", "Packung")).toBe("Packung pro Liter");
  expect(t("%s of %s", 1, 2)).toBe("1 of 2");
  expect(t("%s of %s", 1)).toBe("1 of %s");
  expect(t("100%% sure")).toBe("100% sure");
  expect(format("%d items", [3])).toBe("3 items");
  await reset();
});

test("plural forms follow the catalog's rule and fall back to English rules", async () => {
  expect(tn("%s day", "%s days", 1, 1)).toBe("1 day");
  expect(tn("%s day", "%s days", 2, 2)).toBe("2 days");
  await install(
    {
      "plural-forms": russian,
      messages: { "": { "%s day": ["%s день", "%s дня", "%s дней", "%s дня"] } },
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
  await reset();
});

async function connect(localization: unknown, settings: Record<string, string> = {}, extra = {}) {
  const app = await open("./App.tsx", {
    network: {
      ...network,
      [`GET ${server}/api/user/settings`]: { body: settings },
      [`GET ${server}/api/v2/localization`]: { body: localization },
      [`GET ${server}/api/v2/localization?locale=de`]: { body: german },
      [`GET ${server}/api/v2/localization?locale=en`]: { body: english },
      [`GET ${server}/api/v2/shopping-lists`]: { body: [] },
      [`GET ${server}/api/calendar/ical/sharing-link`]: { body: { url: "" } },
      ...extra,
    },
  });
  await app.press("Use development API key");
  await app.press("Connect");
  return app;
}

test("the navigation shows the saved language once it loads", async () => {
  const app = await connect(english, { locale: "de" });
  await app.waitFor("Vorrat");
  await app.waitFor("Einkauf");
  await app.waitFor("Aufgaben");
  await reset();
});

test("a server without translations keeps English", async () => {
  const app = await connect(
    { status: 500, body: { detail: "boom" } },
    {},
    { [`GET ${server}/api/v2/localization`]: { status: 500, body: { detail: "boom" } } },
  );
  await app.waitFor("Oats");
  await app.waitFor("Shopping");
  await reset();
});

test("changing the language in Preferences saves it and re-renders the navigation", async () => {
  const writes: Record<string, unknown> = {};
  const app = await connect(
    english,
    { locale: "en" },
    {
      [`PUT ${server}/api/user/settings/*`]: (req: any) => {
        writes[decodeURIComponent(req.url.split("/").pop())] = JSON.parse(req.body ?? "{}").value;
        return { status: 204 };
      },
    },
  );
  await app.waitFor("Oats");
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
  await reset();
});
