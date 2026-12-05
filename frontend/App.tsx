import { cleanup, effect, lifecycle, mount, signal, Storage, Scroll, Text, View } from "nsh";
import { Button } from "nsh/base";
import { Api, message, type Row } from "./api";
import { changes, reloadAll, remote } from "./data";
import { loadForUser, t } from "./i18n";
import { loadPrefs, prefs } from "./settings";
import { Action, Count, Field, Heading, Icon, Note, Tabs, type IconName } from "./ui";
import { dueDays } from "./format";
import { AppearanceChoice, restoreAppearance } from "./appearance";
import { OfflineIndicator } from "./OfflineIndicator";
import { Nutrition } from "./screens/Nutrition";
import { Stock } from "./screens/Stock";
import { Shopping } from "./screens/Shopping";
import { Meals } from "./screens/Cooking";
import { Household } from "./screens/Household";
import { Catalog } from "./screens/Catalog";
import { Batch } from "./screens/Batch";
import { Overview } from "./screens/Overview";
import { Journal } from "./screens/Journal";
import { CustomData } from "./screens/CustomData";
import { Access } from "./screens/Access";
import { Preferences } from "./screens/Preferences";
function App() {
  const client = signal<Api | null>(null),
    server = signal("http://127.0.0.1:8000"),
    key = signal(""),
    error = signal(""),
    connecting = signal(false);
  restoreAppearance();
  void Storage.getItem("grocy.server")
    .then((value) => {
      if (value && !client()) server.set(value);
    })
    .catch(() => {});
  async function connect() {
    if (connecting()) return;
    connecting.set(true);
    error.set("");
    try {
      const api = new Api(server(), key(), () => {
        client.set(null);
        error.set(t("Your session has expired. Enter your API key to reconnect."));
      });
      await api.request("/api/system/info");
      void Storage.setItem("grocy.server", api.base).catch(() => {});
      client.set(api);
      key.set("");
    } catch (e) {
      error.set(message(e));
    } finally {
      connecting.set(false);
    }
  }
  return (
    <View class="flex-1 bg-background font-sans pt-[env(safe-area-inset-top)] pl-[env(safe-area-inset-left)] pr-[env(safe-area-inset-right)]">
      {client() ? (
        <Workspace
          api={client()!}
          onDisconnect={() => {
            client.set(null);
            key.set("");
          }}
        />
      ) : (
        <Scroll class="flex-1">
          <View class="w-full max-w-[400px] self-center px-6 py-16 md:py-24 gap-8">
            <View class="flex-row items-center gap-2.5">
              <Mark />
              <Text class="text-[15px] font-semibold tracking-tight text-foreground">
                {t("Grocy Next")}
              </Text>
            </View>
            <View class="gap-2">
              <Heading title="Connect your household" />
              <Note>
                {t(
                  "Your pantry, shopping lists, and household routines, together. Connect to your Grocy server to get started.",
                )}
              </Note>
            </View>
            <View class="gap-4">
              <Field
                label="Server URL"
                value={server()}
                onChange={(v) => server.set(v)}
                placeholder="https://grocy.example.com"
              />
              <Field
                label="API key"
                value={key()}
                secret
                onChange={(v) => key.set(v)}
                onSubmit={() => void connect()}
              />
              <Note>{t("Your key stays in memory until you disconnect or reload.")}</Note>
              {error() ? <Note error>{error()}</Note> : null}
              <Action
                label={connecting() ? t("Connecting…") : t("Connect")}
                primary
                disabled={connecting()}
                onPress={() => void connect()}
              />
            </View>
            <View class="gap-3 pt-6 border-t border-border">
              <Note>
                {t(
                  "On another device, use your server’s network address or the web origin that proxies the API. Localhost always means this device.",
                )}
              </Note>
              <View class="self-start">
                <Action
                  label="Use development API key"
                  quiet
                  compact
                  onPress={() => {
                    key.set("dev-key");
                  }}
                />
              </View>
            </View>
          </View>
        </Scroll>
      )}
    </View>
  );
}
/** Due today or earlier. */
const due = (d: unknown) => {
  const n = dueDays(d ? String(d) : null);
  return n != null && n <= 0;
};
const rows = (r: Row) => (r.rows ?? []) as Row[];
function Workspace(p: { api: Api; onDisconnect: () => void }) {
  const page = signal("Stock"),
    batchMode = signal("Purchase"),
    settingsTab = signal("Records");
  const pages: { name: string; icon: IconName }[] = [
    { name: "Stock", icon: "package" },
    { name: "Shopping", icon: "cart" },
    { name: "Meals", icon: "utensils" },
    { name: "Chores", icon: "circle-check" },
  ];
  const proposals = remote((s) =>
    p.api.request<Row[]>("/api/v2/nutrition/proposals", "GET", undefined, s),
  );
  const pending = () => proposals.data()?.length ?? 0;
  /** What is waiting to be acted on: items left on the default list, chores overdue or due today. */
  const counts = remote(async (s) => {
    const [lists, tasks, chores, batteries] = await Promise.all([
      p.api.v2("/api/v2/shopping-lists", { signal: s }),
      p.api.v2("/api/v2/tasks/overview", { signal: s }),
      p.api.v2("/api/v2/chores/overview", { signal: s }),
      p.api.v2("/api/v2/batteries/overview", { signal: s }),
    ]);
    const list = lists[0]
      ? await p.api.v2("/api/v2/shopping-lists/{shopping_list_id}", {
          params: { shopping_list_id: lists[0].id },
          signal: s,
        })
      : { items: [] };
    return {
      Shopping: (list.items as Row[]).filter((r) => !r.done).length,
      Chores:
        rows(tasks).filter((r) => !Number(r.done) && due(r.due_date)).length +
        rows(chores).filter((r) => due(r.next_estimated_execution_time)).length +
        rows(batteries).filter(
          (r) => Number(r.charge_interval_days) > 0 && due(r.next_estimated_charge_time),
        ).length,
    } as Record<string, number>;
  });
  const count = (name: string) => counts.data()?.[name] ?? 0;
  // The catalog follows the saved language; a failure leaves English.
  void loadPrefs(p.api).then(() => loadForUser(p.api, prefs()));
  // Live refresh: the server's change time is cheap to read; reload what is on screen when it moves.
  let changed = "";
  async function watch(reload: boolean) {
    if (lifecycle() === "background") return;
    try {
      const found = String(
        (await p.api.request<Row>("/api/system/db-changed-time"))?.changed_time ?? "",
      );
      const moved = reload && changed && found && found !== changed;
      if (found) changed = found;
      if (moved) {
        void loadPrefs(p.api);
        reloadAll();
      }
    } catch {
      // The next tick tries again; a lost connection shows on the next action.
    }
  }
  void watch(false);
  const timer = setInterval(() => void watch(true), 30000);
  cleanup(() => clearInterval(timer));
  // Refetch the summaries when the destination changes or any screen saves.
  effect(() => {
    page();
    // This client's own writes move the change time too; take them as the baseline.
    if (changes()) void watch(false);
    void counts.refresh();
    void proposals.refresh();
  });
  return (
    <View class="flex-1 md:flex-row bg-background">
      <View class="hidden md:flex md:flex-col w-[232px] shrink-0 bg-rail border-r border-border px-3 pt-5 pb-4 gap-6">
        <View class="flex-row items-center gap-2.5 px-2.5">
          <Mark />
          <Text class="text-[15px] font-semibold tracking-tight text-foreground">
            {t("Grocy Next")}
          </Text>
        </View>
        <View class="gap-0.5">
          <Nav
            label="Overview"
            icon="house"
            selected={page() === "Overview"}
            onPress={() => page.set("Overview")}
          />
          <Each of={pages}>
            {(item) => (
              <Nav
                label={item().name}
                icon={item().icon}
                count={count(item().name)}
                selected={page() === item().name}
                onPress={() => page.set(item().name)}
              />
            )}
          </Each>
        </View>
        <View class="gap-1 pt-4 border-t border-border">
          <Nav
            label="Batch"
            icon="scan"
            selected={page() === "Batch"}
            onPress={() => page.set("Batch")}
          />
          <Text class="px-2.5 text-xs text-muted-foreground">
            {t("Purchase, consume, open, or count several products.")}
          </Text>
          <Nav
            label="Journal"
            icon="calendar"
            selected={page() === "Journal"}
            onPress={() => page.set("Journal")}
          />
        </View>
        <View class="flex-1" />
        <View class="gap-0.5">
          <Text style={{ numberOfLines: 1 }} class="px-2.5 pb-2 text-xs text-muted-foreground">
            {p.api.base}
          </Text>
          <Nav
            label="Review"
            icon="inbox"
            count={pending()}
            strong
            selected={page() === "Review"}
            onPress={() => page.set("Review")}
          />
          <Nav
            label="Settings"
            icon="settings"
            selected={page() === "Settings"}
            onPress={() => page.set("Settings")}
          />
        </View>
      </View>
      <View class="flex-1 min-w-0 min-h-0">
        <View class="md:hidden flex-row items-center justify-between gap-2 pl-2 pr-2 min-h-14 border-b border-border bg-background">
          <Button
            accessibilityLabel={t("Overview")}
            selected={page() === "Overview"}
            onPress={() => page.set("Overview")}
            class={`min-h-11 px-2 flex-row items-center gap-2.5 rounded-lg ${page() === "Overview" ? "bg-selected" : ""} focus:outline-2 focus:outline-ring`}
          >
            <Mark />
            <Text class="text-[15px] font-semibold tracking-tight text-foreground">
              {t("Grocy Next")}
            </Text>
          </Button>
          <View class="flex-row items-center">
            <IconButton
              label="Batch"
              icon="scan"
              selected={page() === "Batch"}
              onPress={() => page.set("Batch")}
            />
            <IconButton
              label={pending() ? t("Review, %s pending", pending()) : t("Review")}
              icon="inbox"
              count={pending()}
              selected={page() === "Review"}
              onPress={() => page.set("Review")}
            />
            <IconButton
              label="Settings"
              icon="settings"
              selected={page() === "Settings"}
              onPress={() => page.set("Settings")}
            />
          </View>
        </View>
        <Each of={[page()]}>
          {() => (
            <Scroll class="flex-1">
              <View class="w-full max-w-[1120px] self-center px-4 pt-5 pb-8 md:px-10 md:pt-8 md:pb-12 gap-6">
                {page() === "Overview" ? (
                  <Overview
                    api={p.api}
                    navigate={(name) => page.set(name)}
                    batch={(name) => {
                      batchMode.set(name);
                      page.set("Batch");
                    }}
                  />
                ) : null}
                {page() === "Batch" ? <Batch api={p.api} initialMode={batchMode()} /> : null}
                {page() === "Stock" ? <Stock api={p.api} /> : null}
                {page() === "Shopping" ? (
                  <View class="gap-3">
                    <OfflineIndicator api={p.api} />
                    <Shopping api={p.api} />
                  </View>
                ) : null}
                {page() === "Meals" ? <Meals api={p.api} /> : null}
                {page() === "Chores" ? <Household api={p.api} /> : null}
                {page() === "Journal" ? <Journal api={p.api} /> : null}
                {page() === "Review" ? (
                  <View class="gap-5">
                    <View class="gap-1">
                      <View class="flex-row items-center min-h-11">
                        <Heading
                          title="Review"
                          detail={pending() ? t("%s pending", pending()) : undefined}
                        />
                      </View>
                      <Note>
                        {t("Changes proposed by assistants wait here until you approve them.")}
                      </Note>
                    </View>
                    <Nutrition api={p.api} onReviewed={() => void proposals.refresh()} />
                  </View>
                ) : null}
                {page() === "Settings" ? (
                  <View class="gap-5">
                    <View class="gap-1">
                      <View class="flex-row justify-between items-center gap-3 min-h-11">
                        <Heading title="Settings" />
                        <Action label="Disconnect" icon="log-out" onPress={p.onDisconnect} />
                      </View>
                      <Note>{t("Connected to %s", p.api.base)}</Note>
                    </View>
                    <Tabs
                      items={["Records", "Custom data", "Users and keys", "Preferences"]}
                      value={settingsTab()}
                      onChange={(v) => settingsTab.set(v)}
                    />
                    <Each of={[settingsTab()]}>
                      {(tab) =>
                        tab() === "Custom data" ? (
                          <CustomData api={p.api} />
                        ) : tab() === "Users and keys" ? (
                          <Access api={p.api} />
                        ) : tab() === "Preferences" ? (
                          <Preferences api={p.api} />
                        ) : (
                          <Catalog api={p.api} />
                        )
                      }
                    </Each>
                    <AppearanceChoice />
                  </View>
                ) : null}
              </View>
            </Scroll>
          )}
        </Each>
        <View class="md:hidden flex-row bg-background border-t border-border pb-[env(safe-area-inset-bottom)]">
          <Each of={pages}>
            {(item) => (
              <View class="flex-1">
                <Tab
                  label={item().name}
                  icon={item().icon}
                  count={count(item().name)}
                  selected={page() === item().name}
                  onPress={() => page.set(item().name)}
                />
              </View>
            )}
          </Each>
        </View>
      </View>
    </View>
  );
}
/** The mark: an ink tile with a saffron corner. */
function Mark() {
  return (
    <View class="w-[22px] h-[22px] rounded-[6px] bg-foreground relative">
      <View class="absolute right-[3px] bottom-[3px] w-[7px] h-[7px] rounded-full bg-primary" />
    </View>
  );
}
function Nav(p: {
  label: string;
  icon: IconName;
  selected: boolean;
  onPress: () => void;
  count?: number;
  /** Saffron count: reserved for assistant changes waiting in Review. */
  strong?: boolean;
}) {
  return (
    <Button
      selected={p.selected}
      onPress={p.onPress}
      class={`min-h-9 px-2.5 flex-row items-center gap-2.5 rounded-lg ${p.selected ? "bg-card border border-border shadow-xs" : "border border-transparent hover:bg-accent"} focus:outline-2 focus:outline-offset-2 focus:outline-ring`}
    >
      <Icon name={p.icon} size={16} tint={p.selected ? "foreground" : "muted-foreground"} />
      <Text
        class={`flex-1 text-sm ${p.selected ? "font-medium text-foreground" : "text-ink-soft"}`}
      >
        {t(p.label)}
      </Text>
      {p.count ? <Count value={p.count} strong={p.strong} /> : null}
      {p.selected && !p.count ? <View class="w-1.5 h-1.5 rounded-full bg-primary" /> : null}
    </Button>
  );
}
function IconButton(p: {
  label: string;
  icon: IconName;
  selected: boolean;
  onPress: () => void;
  count?: number;
}) {
  return (
    <Button
      accessibilityLabel={t(p.label)}
      selected={p.selected}
      onPress={p.onPress}
      class={`w-11 h-11 rounded-lg items-center justify-center relative ${p.selected ? "bg-selected" : ""} focus:outline-2 focus:outline-ring`}
    >
      <Icon name={p.icon} size={20} tint="foreground" />
      {p.count ? (
        <View class="absolute top-1 right-1">
          <Count value={p.count} strong />
        </View>
      ) : null}
    </Button>
  );
}
function Tab(p: {
  label: string;
  icon: IconName;
  selected: boolean;
  onPress: () => void;
  count?: number;
}) {
  return (
    <Button
      selected={p.selected}
      onPress={p.onPress}
      class="min-h-14 pt-2 pb-1.5 items-center justify-center gap-1 focus:outline-2 focus:outline-ring"
    >
      <View
        class={`absolute top-0 h-0.5 w-8 rounded-full ${p.selected ? "bg-primary" : "bg-transparent"}`}
      />
      <Icon name={p.icon} size={20} tint={p.selected ? "foreground" : "muted-foreground"} />
      <Text
        class={`text-[11px] ${p.selected ? "font-medium text-foreground" : "text-muted-foreground"}`}
      >
        {t(p.label)}
      </Text>
      {/* After the label in reading order, so the tab reads "Shopping 2"; drawn on the icon's corner. */}
      {p.count ? (
        <View class="absolute top-1 left-1/2 ml-[3px] min-w-4 h-4 px-1 rounded-full bg-foreground items-center justify-center">
          <Text class="text-[10.5px] leading-4 font-semibold tabular-nums text-background">
            {String(p.count)}
          </Text>
        </View>
      ) : null}
    </Button>
  );
}
mount(App);
