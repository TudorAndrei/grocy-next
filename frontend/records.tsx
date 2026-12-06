import { signal, View, type JSX } from "nsh";
import type { Row } from "./api";
import { LoadState, type operations, type Resource } from "./data";
import { Action, Empty, Feedback, Panel, Search, Subheading } from "./ui";
import type { Msg } from "./i18n";

/**
 * A searchable list of records with an add action and an editor sheet: the heading
 * with its count, the search, what shows when there is nothing or nothing matches,
 * and one `row` per record that matches the search.
 */
export function RecordList(p: {
  title: Msg;
  of: Resource;
  rows: Row[];
  op: ReturnType<typeof operations>;
  /** The text a search looks in. */
  text: (r: Row) => string;
  searchLabel: Msg;
  searchPlaceholder?: Msg;
  empty: { title: Msg; detail: Msg };
  noMatch: (query: string) => Msg;
  addLabel: Msg;
  addDisabled?: boolean;
  onAdd: () => void;
  /** Leaves the action's error to the editor while it is open. */
  quietWhileEditing?: boolean;
  editor: {
    open: boolean;
    title: Msg;
    saveLabel: Msg;
    saveDisabled?: boolean;
    onSave: () => void;
    onClose: () => void;
    children?: JSX.Element;
  };
  row: (r: Row) => JSX.Element;
  /** Further sheets the list opens. */
  children?: JSX.Element;
}) {
  const query = signal("");
  const loaded = () => !p.of.loading() && !p.of.error();
  const visible = () => {
    const q = query().trim().toLowerCase();
    return p.rows.filter((r) => p.text(r).toLowerCase().includes(q));
  };
  return (
    <View class="gap-4">
      <View class="gap-3 md:flex-row md:items-center md:justify-between">
        <Subheading title={p.title} detail={loaded() ? String(p.rows.length) : undefined} />
        <View class="flex-row items-center gap-2">
          <Search
            label={p.searchLabel}
            placeholder={p.searchPlaceholder}
            value={query()}
            onChange={(v) => query.set(v)}
          />
          <Action
            label={p.addLabel}
            icon="plus"
            primary
            disabled={p.addDisabled}
            onPress={p.onAdd}
          />
        </View>
      </View>
      <Feedback
        error={p.quietWhileEditing && p.editor.open ? "" : p.op.error()}
        success={p.op.success()}
      />
      <Panel
        open={p.editor.open}
        title={p.editor.title}
        onClose={p.editor.onClose}
        busy={p.op.busy()}
        footer={
          <View class="gap-2">
            <Feedback error={p.op.error()} success="" />
            <Action
              label={p.editor.saveLabel}
              primary
              disabled={p.op.busy() || p.editor.saveDisabled}
              onPress={p.editor.onSave}
            />
          </View>
        }
      >
        {p.editor.children}
      </Panel>
      {p.children}
      <LoadState of={p.of} />
      {loaded() && !p.rows.length ? (
        <Empty title={p.empty.title} detail={p.empty.detail} />
      ) : loaded() && !visible().length ? (
        <Empty title="No matches" detail={p.noMatch(query().trim())}>
          <Action label="Clear search" quiet onPress={() => query.set("")} />
        </Empty>
      ) : null}
      <View class="border-t border-border">
        <Each of={loaded() ? visible() : []}>{(r) => p.row(r())}</Each>
      </View>
    </View>
  );
}
