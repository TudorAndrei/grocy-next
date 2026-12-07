import { Clipboard, signal, Text, View } from "nsh";
import { Api, type Row } from "../api";
import { positive } from "../format";
import { remote, operations, LoadState } from "../data";
import { languageName, languages, loadLocalization, locale, t } from "../i18n";
import {
  defaults,
  flagSetting,
  loadPrefs,
  numberSetting,
  resetPref,
  savePref,
  dueKinds,
  dueSoonKey,
  localeKey,
  userSettings,
  type DueKind,
  type SettingKey,
} from "../settings";
import { Download } from "../files";
import { Action, Choice, Field, Note, Subheading, Surface, Toggle, Feedback } from "../ui";
import { message } from "../errors";
import { routes } from "../queries";

const dayLabels: Record<DueKind, string> = {
  stock: "Stock due soon (days)",
  chores: "Chores due soon (days)",
  batteries: "Batteries due soon (days)",
  tasks: "Tasks due soon (days)",
};
const days = dueKinds.map((kind) => [dueSoonKey(kind), dayLabels[kind]] as const);
const listKey: SettingKey = "shopping_list_auto_add_below_min_stock_amount_list_id";
const swapKey: SettingKey = "chores_overview_swap_tracking_buttons";
const consumeKey: SettingKey = "stock_default_consume_amount";

function whole(value: string, label: string): number {
  const n = Number(value);
  if (!value.trim() || !Number.isInteger(n) || n < 0)
    throw new Error(t("%s: enter a whole number of days, zero or more.", t(label)));
  return n;
}

/** The saved language, or the one the server chose when none is saved. */
const savedLanguage = () => String(userSettings()[localeKey] || locale());

/** Settings that belong to the signed-in user, and the calendar link. */
export function Preferences(p: { api: Api }) {
  const draft = signal<Record<string, string>>({}),
    swap = signal(false),
    list = signal(""),
    language = signal(""),
    link = signal(""),
    copied = signal("");
  // A reload from elsewhere never overwrites what is being typed.
  let dirty = false;
  const edit =
    <T,>(set: (v: T) => void) =>
    (v: T) => {
      dirty = true;
      set(v);
    };
  const state = remote(async (s) => {
    await loadPrefs(p.api, s);
    if (!dirty) {
      const values: Record<string, string> = {};
      for (const [key] of days) values[key] = String(numberSetting(key));
      values[consumeKey] = String(numberSetting(consumeKey));
      draft.set(values);
      swap.set(flagSetting(swapKey));
      list.set(String(numberSetting(listKey)));
      language.set(savedLanguage());
    }
    const [lists, shared] = await Promise.all([
      p.api.v2(routes.shoppingLists, { signal: s }),
      // A server without a sharing link still offers the calendar download.
      p.api.request<Row>("/api/calendar/ical/sharing-link", "GET", undefined, s).catch(() => null),
    ]);
    link.set(String(shared?.url ?? ""));
    return { lists };
  });
  const op = operations(async () => {
    dirty = false;
    await state.refresh();
  });
  async function save() {
    await op.run(async () => {
      const values: Partial<Record<SettingKey, unknown>> = {};
      for (const [key, label] of days) values[key] = whole(draft()[key] ?? "", label);
      values[consumeKey] = positive(draft()[consumeKey] ?? "");
      values[swapKey] = swap();
      if (list()) values[listKey] = Number(list());
      for (const [key, value] of Object.entries(values))
        await savePref(p.api, key as SettingKey, value);
      if (language() && language() !== savedLanguage()) {
        await savePref(p.api, localeKey, language());
        await loadLocalization(p.api, language());
      }
    }, "Preferences saved.");
  }
  async function reset() {
    await op.run(async () => {
      for (const key of Object.keys(defaults) as SettingKey[]) await resetPref(p.api, key);
      if (userSettings()[localeKey]) {
        await resetPref(p.api, localeKey);
        await loadLocalization(p.api);
      }
    }, "Preferences reset to the server defaults.");
  }
  async function copy() {
    try {
      await Clipboard.writeText(link());
      copied.set(t("Link copied."));
    } catch (e) {
      copied.set(t("Couldn’t copy. %s", message(e)));
    }
  }
  return (
    <View class="gap-6">
      <LoadState of={state} keep />
      <View class="gap-4">
        <Subheading title="Preferences" />
        <Note>{t("These settings belong to you. Other users keep their own.")}</Note>
        <View class="gap-4 md:max-w-[420px]">
          <Each of={days}>
            {(d) => (
              <Field
                label={d()[1]}
                numeric
                value={draft()[d()[0]] ?? ""}
                onChange={edit((v: string) => draft.set({ ...draft(), [d()[0]]: v }))}
              />
            )}
          </Each>
          <Field
            label="Quick use amount when a product has none"
            numeric
            value={draft()[consumeKey] ?? ""}
            onChange={edit((v: string) => draft.set({ ...draft(), [consumeKey]: v }))}
          />
          {languages().length ? (
            <Choice
              label="Language"
              value={language()}
              items={languages().map((code) => ({ value: code, title: languageName(code) }))}
              onChange={edit((v: string) => language.set(v))}
            />
          ) : null}
          <Choice
            label="Shopping list for items below minimum stock"
            value={list()}
            items={(state.data()?.lists ?? []).map((r) => ({
              value: String(r.id),
              title: r.name || String(r.id),
            }))}
            onChange={edit((v: string) => list.set(v))}
          />
          <Toggle
            label="Chores: track at the scheduled time first, with Track now in the menu"
            checked={swap()}
            onChange={edit((v: boolean) => swap.set(v))}
          />
        </View>
        <Feedback error={op.error()} success={op.success()} />
        <View class="flex-row flex-wrap gap-2">
          <Action
            label="Save preferences"
            primary
            disabled={op.busy() || state.loading()}
            onPress={() => void save()}
          />
          <Action
            label="Reset preferences"
            quiet
            disabled={op.busy() || state.loading()}
            onPress={() => void reset()}
          />
        </View>
        <Note>
          {t(
            "Defaults: %s days for every due-soon setting, quick use of %s.",
            defaults.stock_due_soon_days,
            defaults.stock_default_consume_amount,
          )}
        </Note>
      </View>
      <View class="gap-3 pt-6 border-t border-border">
        <Subheading title="Calendar" />
        <Note>
          {t(
            "Subscribe to meals, chores, tasks and due dates from a calendar app. Anyone with this link can read the calendar, so share it with care.",
          )}
        </Note>
        {link() ? (
          <Surface>
            <Text
              accessibilityLabel={t("Calendar subscription link")}
              class="text-sm text-foreground"
            >
              {link()}
            </Text>
          </Surface>
        ) : (
          <Note>{t("No subscription link is available from this server.")}</Note>
        )}
        <View class="flex-row flex-wrap gap-2 items-start">
          {link() ? <Action label="Copy calendar link" onPress={() => void copy()} /> : null}
          <Download
            url={() => link() || p.api.downloadUrl("/api/calendar/ical")}
            label="Download calendar"
            done="Calendar opened."
          />
        </View>
        {copied() ? <Note>{copied()}</Note> : null}
      </View>
    </View>
  );
}
