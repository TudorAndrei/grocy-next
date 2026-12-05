import { Clipboard, signal, Text, View } from "nsh";
import { Button } from "nsh/base";
import { Api, type Row } from "../api";
import { remote, operations, Feedback, LoadState } from "../data";
import { Picture } from "./Media";
import {
  Action,
  Choice,
  DateField,
  Empty,
  Field,
  Icon,
  Note,
  Panel,
  Search,
  Subheading,
  Surface,
  Tabs,
  Toggle,
} from "../ui";
import { addDays, dateISO, isNever, shortDate } from "../format";
import { t } from "../i18n";

const focusRing = "focus:outline-2 focus:outline-offset-2 focus:outline-ring";

/** Plain names for Grocy's permission hierarchy, by permission name. */
const permissionLabels: Record<string, string> = {
  ADMIN: "Full access (administrator)",
  USERS: "Manage users",
  USERS_CREATE: "Add users",
  USERS_EDIT: "Edit users",
  USERS_READ: "See users",
  USERS_EDIT_SELF: "Edit own profile",
  STOCK: "Stock",
  SHOPPINGLIST: "Shopping lists",
  RECIPES: "Recipes",
  CHORES: "Chores",
  BATTERIES: "Batteries",
  TASKS: "Tasks",
  EQUIPMENT: "Equipment",
  CALENDAR: "Calendar",
  STOCK_PURCHASE: "Purchase",
  STOCK_CONSUME: "Consume",
  STOCK_INVENTORY: "Count stock",
  STOCK_TRANSFER: "Move stock",
  STOCK_OPEN: "Mark opened",
  STOCK_EDIT: "Edit stock entries",
  SHOPPINGLIST_ITEMS_ADD: "Add items",
  SHOPPINGLIST_ITEMS_DELETE: "Remove items",
  RECIPES_MEALPLAN: "Meal plan",
  CHORE_TRACK_EXECUTION: "Complete chores",
  CHORE_UNDO_EXECUTION: "Undo chore completions",
  BATTERIES_TRACK_CHARGE_CYCLE: "Record charges",
  BATTERIES_UNDO_CHARGE_CYCLE: "Undo charges",
  TASKS_UNDO_EXECUTION: "Undo task completions",
  TASKS_MARK_COMPLETED: "Complete tasks",
  MASTER_DATA_EDIT: "Edit catalog records",
};

const has = (r?: Row) => Boolean(r && Number(r.has_permission));
const keyName = (k: Row) => String(k.description || t("Key %s", k.id));
type Permission = { id: number; name: string; parent: number | null; depth: number };
const label = (perm: Permission) => t(permissionLabels[perm.name] ?? perm.name);
const userName = (u?: Row | null) =>
  u ? String(u.display_name || u.username || t("User %s", u.id)) : "";

/** Users, their permissions, and the API keys clients connect with. */
export function Access(p: { api: Api }) {
  const view = signal("Users");
  return (
    <View class="gap-5">
      <Tabs items={["Users", "API keys"]} value={view()} onChange={(v) => view.set(v)} />
      <Each of={[view()]}>
        {(v) => (v() === "Users" ? <Users api={p.api} /> : <Keys api={p.api} />)}
      </Each>
    </View>
  );
}

function RowAction(p: {
  icon: "pencil" | "trash" | "settings";
  label: string;
  onPress: () => void;
  disabled?: boolean;
}) {
  return (
    <Button
      accessibilityLabel={t(p.label)}
      disabled={p.disabled}
      onPress={p.onPress}
      class={`w-11 h-11 md:w-8 md:h-8 rounded-md items-center justify-center hover:bg-accent active:bg-accent ${focusRing} disabled:opacity-40`}
    >
      <Icon name={p.icon} size={15} />
    </Button>
  );
}

/** The inline delete confirmation shared by both lists. */
function ConfirmDelete(p: {
  text: string;
  keep: string;
  busy: boolean;
  onKeep: () => void;
  onConfirm: () => void;
}) {
  return (
    <View class="mb-3 md:mx-3 rounded-lg bg-danger-soft px-3 py-2.5 gap-2 md:flex-row md:items-center md:justify-between">
      <View class="flex-row items-center gap-2 flex-1 min-w-0">
        <Icon name="alert" size={15} tint="destructive" />
        <Text role="alert" class="text-sm text-foreground flex-1">
          {p.text}
        </Text>
      </View>
      <View class="flex-row gap-2 justify-end">
        <Action label={p.keep} quiet onPress={p.onKeep} />
        <Action
          label="Confirm delete"
          danger
          icon="trash"
          disabled={p.busy}
          onPress={p.onConfirm}
        />
      </View>
    </View>
  );
}

function Users(p: { api: Api }) {
  const state = remote(async (s) => {
    const [users, me] = await Promise.all([
      p.api.request<Row[]>("/api/users", "GET", undefined, s),
      p.api.request<Row[] | Row>("/api/user", "GET", undefined, s).catch(() => null),
    ]);
    const current = Array.isArray(me) ? me[0] : me;
    return { users, current: current?.id == null ? null : Number(current.id) };
  });
  const op = operations(state.refresh);
  const query = signal(""),
    deleting = signal<number | null>(null),
    editing = signal(false),
    id = signal<number | undefined>(undefined),
    original = signal<Row | null>(null),
    draft = signal({ username: "", first_name: "", last_name: "", password: "" }),
    permissionsFor = signal<Row | null>(null);
  const users = () => state.data()?.users ?? [];
  const isMe = (u: Row) => state.data()?.current === Number(u.id);
  function edit(u?: Row) {
    deleting.set(null);
    id.set(u ? Number(u.id) : undefined);
    original.set(u ?? null);
    draft.set({
      username: String(u?.username ?? ""),
      first_name: String(u?.first_name ?? ""),
      last_name: String(u?.last_name ?? ""),
      password: "",
    });
    editing.set(true);
  }
  async function save() {
    const d = draft();
    const ok = await op.run(
      async () => {
        const username = d.username.trim();
        if (!username) throw new Error(t("Username is required."));
        const body: Row = {
          username,
          first_name: d.first_name.trim(),
          last_name: d.last_name.trim(),
        };
        if (id() == null) {
          if (!d.password) throw new Error(t("Password is required."));
          body.password = d.password;
          await p.api.post("/api/users", body);
        } else {
          // Editing sends the whole profile; keep the current picture.
          body.password = d.password;
          body.picture_file_name = original()?.picture_file_name ?? null;
          await p.api.request(`/api/users/${id()}`, "PUT", body);
        }
      },
      id() == null ? t("User added.") : t("User saved."),
    );
    if (ok) editing.set(false);
  }
  const visible = () => {
    const q = query().trim().toLowerCase();
    return users().filter((u) => [userName(u), u.username].join(" ").toLowerCase().includes(q));
  };
  const loaded = () => !state.loading() && !state.error();
  return (
    <View class="gap-4">
      <View class="gap-3 md:flex-row md:items-center md:justify-between">
        <Subheading title="Users" detail={loaded() ? String(users().length) : undefined} />
        <View class="flex-row items-center gap-2">
          <Search label="Search users" value={query()} onChange={(v) => query.set(v)} />
          <Action label="Add user" icon="plus" primary onPress={() => edit()} />
        </View>
      </View>
      <Feedback error={op.error()} success={op.success()} />
      <Panel
        open={editing()}
        title={id() == null ? t("New user") : t("Edit user")}
        onClose={() => editing.set(false)}
        busy={op.busy()}
        footer={
          <View class="gap-2">
            <Feedback error={op.error()} success="" />
            <Action
              label={id() == null ? t("Create user") : t("Save user")}
              primary
              disabled={op.busy()}
              onPress={() => void save()}
            />
          </View>
        }
      >
        <Field
          label="Username"
          value={draft().username}
          onChange={(v) => draft.set({ ...draft(), username: v })}
        />
        <Field
          label="First name"
          value={draft().first_name}
          onChange={(v) => draft.set({ ...draft(), first_name: v })}
        />
        <Field
          label="Last name"
          value={draft().last_name}
          onChange={(v) => draft.set({ ...draft(), last_name: v })}
        />
        <View class="gap-1.5">
          <Field
            label={id() == null ? t("Password") : t("New password")}
            value={draft().password}
            secret
            onChange={(v) => draft.set({ ...draft(), password: v })}
          />
          {id() != null ? <Note>{t("Leave blank to keep the current password.")}</Note> : null}
        </View>
        {id() != null ? (
          <Each of={[id()!]}>
            {(userId) => (
              <Picture
                api={p.api}
                group="userpictures"
                entity="users"
                id={userId()}
                name={userName(original())}
                file={original()?.picture_file_name}
                save={(file) =>
                  // The user route replaces the whole profile; an empty password keeps the current one.
                  p.api.request(`/api/users/${userId()}`, "PUT", {
                    username: original()?.username,
                    first_name: original()?.first_name ?? "",
                    last_name: original()?.last_name ?? "",
                    password: "",
                    picture_file_name: file,
                  })
                }
                onChange={(file) => {
                  original.set({ ...original()!, picture_file_name: file });
                  void state.refresh();
                }}
              />
            )}
          </Each>
        ) : null}
      </Panel>
      <Each of={permissionsFor() ? [permissionsFor()!] : []}>
        {(u) => (
          <Permissions
            api={p.api}
            user={u()}
            self={isMe(u())}
            onClose={() => permissionsFor.set(null)}
            onSaved={() => {
              permissionsFor.set(null);
              op.error.set("");
              op.success.set(t("Permissions saved for %s.", userName(u())));
            }}
          />
        )}
      </Each>
      <LoadState loading={state.loading()} error={state.error()} retry={state.refresh} />
      {loaded() && !users().length ? (
        <Empty title="No users yet" detail="Add the first user and they will be listed here." />
      ) : loaded() && !visible().length ? (
        <Empty title="No matches" detail={t("No user matches “%s”.", query().trim())}>
          <Action label="Clear search" quiet onPress={() => query.set("")} />
        </Empty>
      ) : null}
      <View class="border-t border-border">
        <Each of={loaded() ? visible() : []}>
          {(u) => (
            <View class="border-b border-border">
              <View class="flex-row items-center gap-3 min-h-[60px] md:min-h-[52px] py-2 md:pl-3">
                <View class="flex-1 min-w-0 gap-0.5 md:flex-row md:items-center md:gap-6">
                  <Text
                    style={{ numberOfLines: 1 }}
                    class="text-[15px] md:text-sm font-medium text-foreground md:w-2/5 md:shrink-0"
                  >
                    {userName(u())}
                  </Text>
                  <Text
                    style={{ numberOfLines: 1 }}
                    class="text-[13px] text-muted-foreground min-w-0 md:flex-1"
                  >
                    {[u().username, isMe(u()) ? t("You") : ""].filter(Boolean).join(" · ")}
                  </Text>
                </View>
                <View class="flex-row items-center md:gap-0.5">
                  <RowAction
                    icon="settings"
                    label={t("Permissions for %s", userName(u()))}
                    disabled={op.busy()}
                    onPress={() => {
                      deleting.set(null);
                      permissionsFor.set(u());
                    }}
                  />
                  <RowAction
                    icon="pencil"
                    label={t("Edit %s", userName(u()))}
                    disabled={op.busy()}
                    onPress={() => edit(u())}
                  />
                  {isMe(u()) ? null : (
                    <RowAction
                      icon="trash"
                      label={t("Delete %s", userName(u()))}
                      disabled={op.busy()}
                      onPress={() => deleting.set(Number(u().id))}
                    />
                  )}
                </View>
              </View>
              {deleting() === Number(u().id) ? (
                <ConfirmDelete
                  text={t(
                    "Delete %s? Their API keys stop working. This cannot be undone.",
                    userName(u()),
                  )}
                  keep="Keep user"
                  busy={op.busy()}
                  onKeep={() => deleting.set(null)}
                  onConfirm={() =>
                    void op.run(async () => {
                      await p.api.request(`/api/users/${u().id}`, "DELETE");
                      deleting.set(null);
                    }, "User deleted.")
                  }
                />
              ) : null}
            </View>
          )}
        </Each>
      </View>
    </View>
  );
}

/** A permission editor: choosing a permission includes everything below it. */
function Permissions(p: {
  api: Api;
  user: Row;
  self: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const chosen = signal<number[]>([]);
  const state = remote(async (s) => {
    const context = await p.api.v2("/api/v2/users/{user_id}/permissions-context", {
      params: { user_id: p.user.id },
      signal: s,
    });
    const rows = context.permissions;
    const byId = new Map<number, Row>(rows.map((r) => [Number(r.permission_id), r]));
    // Stored grants are the granted permissions whose parent is not granted too.
    chosen.set(
      rows
        .filter((r) => has(r) && !has(byId.get(Number(r.parent))))
        .map((r) => Number(r.permission_id)),
    );
    const ordered: Permission[] = [];
    const walk = (parent: number | null, depth: number) => {
      for (const child of rows
        .filter((r) => (r.parent == null ? null : Number(r.parent)) === parent)
        .toSorted((a, b) => Number(a.permission_id) - Number(b.permission_id))) {
        const id = Number(child.permission_id);
        ordered.push({ id, name: String(child.permission_name), parent, depth });
        walk(id, depth + 1);
      }
    };
    walk(null, 0);
    return ordered;
  });
  const saving = operations(async () => {});
  const list = () => state.data() ?? [];
  const find = (id: number | null) => list().find((x) => x.id === id);
  /** The chosen permission above this one, if any. */
  const inheritedFrom = (perm: Permission): Permission | undefined => {
    let parent = find(perm.parent);
    while (parent) {
      if (chosen().includes(parent.id)) return parent;
      parent = find(parent.parent);
    }
    return undefined;
  };
  function toggle(perm: Permission, on: boolean) {
    const below = (id: number): boolean => {
      const x = find(id);
      return Boolean(x && x.parent != null && (x.parent === perm.id || below(x.parent)));
    };
    chosen.set(
      on
        ? [...chosen().filter((id) => !below(id)), perm.id]
        : chosen().filter((id) => id !== perm.id),
    );
  }
  async function save() {
    const ok = await saving.run(
      () =>
        p.api.request(`/api/users/${p.user.id}/permissions`, "PUT", {
          permissions: chosen().toSorted((a, b) => a - b),
        }),
      "Permissions saved.",
    );
    if (ok) p.onSaved();
  }
  return (
    <Panel
      open
      title={t("Permissions for %s", userName(p.user))}
      onClose={p.onClose}
      busy={saving.busy()}
      footer={
        <View class="gap-2">
          <Feedback error={saving.error()} success="" />
          <Action
            label="Save permissions"
            primary
            disabled={saving.busy() || state.loading() || Boolean(state.error())}
            onPress={() => void save()}
          />
        </View>
      }
    >
      <Note>
        {p.self
          ? t(
              "These are your own permissions. Removing administrator access can lock you out of this screen.",
            )
          : t("A permission includes every permission listed under it.")}
      </Note>
      <LoadState loading={state.loading()} error={state.error()} retry={state.refresh} />
      <View>
        <Each of={list()}>
          {(perm) => (
            <View style={{ paddingLeft: perm().depth * 20 }} class="border-b border-border">
              <Toggle
                label={label(perm())}
                checked={chosen().includes(perm().id) || Boolean(inheritedFrom(perm()))}
                disabled={Boolean(inheritedFrom(perm())) || saving.busy()}
                onChange={(on) => toggle(perm(), on)}
              />
            </View>
          )}
        </Each>
      </View>
    </Panel>
  );
}

/** Never-expiring keys carry Grocy's far-future date. */
function expiry(value: unknown): string {
  const text = value == null ? "" : String(value);
  if (!text || isNever(text)) return t("Never expires");
  return t("Expires %s", shortDate(text));
}

function Keys(p: { api: Api }) {
  const state = remote(async (s) => {
    const [keys, users, me] = await Promise.all([
      p.api.v2("/api/v2/api-keys", { signal: s }),
      p.api.request<Row[]>("/api/users", "GET", undefined, s),
      p.api.request<Row[] | Row>("/api/user", "GET", undefined, s).catch(() => null),
    ]);
    const current = Array.isArray(me) ? me[0] : me;
    return { keys, users, current: current?.id == null ? "" : String(current.id) };
  });
  const op = operations(state.refresh);
  const deleting = signal<number | null>(null),
    creating = signal(false),
    owner = signal(""),
    description = signal(""),
    expires = signal(""),
    created = signal<string | null>(null),
    copied = signal("");
  const keys = () => state.data()?.keys ?? [];
  const users = () => state.data()?.users ?? [];
  const ownerName = (id: unknown) =>
    userName(users().find((u) => String(u.id) === String(id))) || t("User %s", id);
  function start() {
    deleting.set(null);
    owner.set(state.data()?.current || String(users()[0]?.id ?? ""));
    description.set("");
    expires.set("");
    created.set(null);
    copied.set("");
    creating.set(true);
  }
  async function create() {
    await op.run(async () => {
      if (!owner()) throw new Error(t("Choose who the key belongs to."));
      if (expires() && expires() < dateISO())
        throw new Error(t("Choose an expiry date that is today or later."));
      const result = await p.api.v2("/api/v2/api-keys", {
        method: "post",
        body: {
          user_id: Number(owner()),
          description: description().trim() || null,
          ...(expires() ? { expires: `${expires()}T23:59:59` } : {}),
        },
      });
      created.set(result.api_key);
    }, "Key created.");
  }
  async function copy() {
    try {
      await Clipboard.writeText(created() ?? "");
      copied.set(t("Key copied."));
    } catch {
      copied.set(t("Couldn’t copy. Select the key and copy it yourself."));
    }
  }
  const loaded = () => !state.loading() && !state.error();
  return (
    <View class="gap-4">
      <View class="gap-3 md:flex-row md:items-center md:justify-between">
        <Subheading title="API keys" detail={loaded() ? String(keys().length) : undefined} />
        <Action label="New key" icon="plus" primary onPress={start} />
      </View>
      <Note>
        {t("Apps and assistants use a key to connect as a user, with that user’s permissions.")}
      </Note>
      <Feedback error={creating() ? "" : op.error()} success={creating() ? "" : op.success()} />
      <Panel
        open={creating()}
        title={created() ? t("Key created") : t("New API key")}
        onClose={() => {
          creating.set(false);
          created.set(null);
        }}
        busy={op.busy()}
        footer={
          created() ? (
            <Action
              label="Done"
              primary
              onPress={() => {
                // The key is shown once: forget it as the sheet closes.
                creating.set(false);
                created.set(null);
              }}
            />
          ) : (
            <View class="gap-2">
              <Feedback error={op.error()} success="" />
              <Action
                label="Create key"
                primary
                disabled={op.busy() || !loaded()}
                onPress={() => void create()}
              />
            </View>
          )
        }
      >
        {created() ? (
          <View class="gap-4">
            <Note>{t("Copy this key now. It will not be shown again.")}</Note>
            <Surface>
              <Text accessibilityLabel="New API key" class="text-sm text-foreground font-mono">
                {created()!}
              </Text>
            </Surface>
            <View class="self-start">
              <Action label="Copy key" icon="check" onPress={() => void copy()} />
            </View>
            {copied() ? <Note>{copied()}</Note> : null}
          </View>
        ) : (
          <View class="gap-5">
            <Choice
              label="Belongs to"
              value={owner()}
              items={users().map((u) => ({ value: String(u.id), title: userName(u) }))}
              onChange={(v) => owner.set(v)}
            />
            <Field
              label="Description"
              value={description()}
              placeholder="Kitchen tablet"
              onChange={(v) => description.set(v)}
            />
            <View class="gap-2">
              <DateField
                label="Expires"
                optional
                emptyLabel="Never"
                value={expires()}
                onChange={(v) => expires.set(v)}
              />
              <View class="flex-row flex-wrap gap-1.5">
                <Action label="In 30 days" onPress={() => expires.set(addDays(dateISO(), 30))} />
                <Action label="In a year" onPress={() => expires.set(addDays(dateISO(), 365))} />
                <Action label="Never expires" onPress={() => expires.set("")} />
              </View>
            </View>
          </View>
        )}
      </Panel>
      <LoadState loading={state.loading()} error={state.error()} retry={state.refresh} />
      {loaded() && !keys().length ? (
        <Empty title="No API keys yet" detail="Create a key to connect an app or assistant." />
      ) : null}
      <View class="border-t border-border">
        <Each of={loaded() ? keys() : []}>
          {(k) => (
            <View class="border-b border-border">
              <View class="flex-row items-center gap-3 min-h-[60px] md:min-h-[52px] py-2 md:pl-3">
                <View class="flex-1 min-w-0 gap-0.5 md:flex-row md:items-center md:gap-6">
                  <Text
                    style={{ numberOfLines: 1 }}
                    class="text-[15px] md:text-sm font-medium text-foreground md:w-2/5 md:shrink-0"
                  >
                    {keyName(k())}
                  </Text>
                  <Text
                    style={{ numberOfLines: 1 }}
                    class="text-[13px] text-muted-foreground tabular-nums min-w-0 md:flex-1"
                  >
                    {`${ownerName(k().user_id)} · ${expiry(k().expires)}`}
                  </Text>
                </View>
                <RowAction
                  icon="trash"
                  label={t("Delete %s", keyName(k()))}
                  disabled={op.busy()}
                  onPress={() => deleting.set(Number(k().id))}
                />
              </View>
              {deleting() === Number(k().id) ? (
                <ConfirmDelete
                  text={t("Delete %s? Apps that use it lose access at once.", keyName(k()))}
                  keep="Keep key"
                  busy={op.busy()}
                  onKeep={() => deleting.set(null)}
                  onConfirm={() =>
                    void op.run(async () => {
                      await p.api.v2("/api/v2/api-keys/{key_id}", {
                        method: "delete",
                        params: { key_id: k().id },
                      });
                      deleting.set(null);
                    }, "Key deleted.")
                  }
                />
              ) : null}
            </View>
          )}
        </Each>
      </View>
    </View>
  );
}
