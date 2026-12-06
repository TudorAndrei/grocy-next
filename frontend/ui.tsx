import { Image, Scroll, Text, View, signal, token, windowSize, type JSX } from "nsh";
import { dueSoon, type DueKind } from "./settings";
import { dateLocale, formatDate, t, tr, type Msg } from "./i18n";
import { dueDays, dueLabel, dueLevel, isNever, shortDate } from "./format";
import { Button, Input, Select, Sheet, DatePicker, Checkbox } from "nsh/base";
import "./assets/fonts/Geist-400.woff2";
import "./assets/fonts/Geist-500.woff2";
import "./assets/fonts/Geist-600.woff2";
import iconPackage from "./assets/icons/package.svg";
import iconCart from "./assets/icons/shopping-cart.svg";
import iconUtensils from "./assets/icons/utensils.svg";
import iconCircleCheck from "./assets/icons/circle-check.svg";
import iconInbox from "./assets/icons/inbox.svg";
import iconSettings from "./assets/icons/settings.svg";
import iconSearch from "./assets/icons/search.svg";
import iconPlus from "./assets/icons/plus.svg";
import iconChevronDown from "./assets/icons/chevron-down.svg";
import iconChevronLeft from "./assets/icons/chevron-left.svg";
import iconChevronRight from "./assets/icons/chevron-right.svg";
import iconX from "./assets/icons/x.svg";
import iconCheck from "./assets/icons/check.svg";
import iconUndo from "./assets/icons/undo-2.svg";
import iconCalendar from "./assets/icons/calendar.svg";
import iconBattery from "./assets/icons/battery.svg";
import iconMinus from "./assets/icons/minus.svg";
import iconTrash from "./assets/icons/trash-2.svg";
import iconPencil from "./assets/icons/pencil.svg";
import iconLogOut from "./assets/icons/log-out.svg";
import iconAlert from "./assets/icons/circle-alert.svg";
import iconHouse from "./assets/icons/house.svg";
import iconScan from "./assets/icons/scan-barcode.svg";

/*
 * Quiet Precision. Colours are theme tokens (frontend/theme.json), used as classes:
 * bg-background, bg-card, text-foreground, text-muted-foreground, border-border,
 * border-input, bg-primary (saffron, used sparingly), text-destructive (expired and
 * overdue only), text-due (due soon), bg-selected.
 */
const icons = {
  package: iconPackage,
  cart: iconCart,
  utensils: iconUtensils,
  "circle-check": iconCircleCheck,
  inbox: iconInbox,
  settings: iconSettings,
  search: iconSearch,
  plus: iconPlus,
  "chevron-down": iconChevronDown,
  "chevron-left": iconChevronLeft,
  "chevron-right": iconChevronRight,
  x: iconX,
  check: iconCheck,
  undo: iconUndo,
  calendar: iconCalendar,
  battery: iconBattery,
  minus: iconMinus,
  trash: iconTrash,
  pencil: iconPencil,
  "log-out": iconLogOut,
  alert: iconAlert,
  house: iconHouse,
  scan: iconScan,
};
export type IconName = keyof typeof icons;
type Tint =
  | "foreground"
  | "muted-foreground"
  | "primary-foreground"
  | "background"
  | "destructive"
  | "due";

/** A 1.5px line icon tinted from a theme token (default: muted text). */
export function Icon(p: { name: IconName; size?: number; tint?: Tint }) {
  const size = p.size ?? 16;
  return (
    <Image
      src={icons[p.name]}
      accessibilityElementsHidden
      importantForAccessibility="no"
      style={{
        width: size,
        height: size,
        tintColor: token(p.tint ?? "muted-foreground"),
      }}
    />
  );
}

/** The saffron focus outline every pressable element carries. */
export const focusRing = "focus:outline-2 focus:outline-offset-2 focus:outline-ring";
/** The same outline drawn inside: for targets at a screen edge or packed tight, where an offset is cut off or covers a neighbour. */
export const focusInset = "focus:outline-2 focus:outline-ring";
/** The desktop layout begins at the `md` breakpoint. */
export const wide = () => windowSize().width >= 768;

export function Action(p: {
  label: Msg;
  onPress: () => void;
  disabled?: boolean;
  primary?: boolean;
  danger?: boolean;
  quiet?: boolean;
  icon?: IconName;
  compact?: boolean;
  accessibilityLabel?: Msg;
}) {
  const shape = p.primary
    ? "bg-primary hover:bg-primary/90 active:bg-primary/80"
    : p.quiet
      ? "bg-transparent hover:bg-accent active:bg-accent"
      : "bg-card border border-input hover:bg-accent active:bg-accent";
  const text = p.primary
    ? "text-primary-foreground"
    : p.danger
      ? "text-destructive"
      : "text-foreground";
  return (
    <Button
      accessibilityLabel={tr(p.accessibilityLabel ?? p.label)}
      onPress={p.onPress}
      disabled={p.disabled}
      class={`${p.compact ? "min-h-9 px-2.5" : "min-h-11 md:min-h-9 px-3"} flex-row gap-1.5 rounded-lg justify-center items-center ${shape} ${focusRing} disabled:opacity-40`}
    >
      {p.icon ? (
        <Icon
          name={p.icon}
          size={15}
          tint={p.primary ? "primary-foreground" : p.danger ? "destructive" : "foreground"}
        />
      ) : null}
      <Text class={`text-sm font-medium ${text}`}>{tr(p.label)}</Text>
    </Button>
  );
}

/** A quiet square button with one icon; the label is for assistive technology. 44pt on phones. */
export function IconButton(p: {
  icon: IconName;
  label: Msg;
  onPress: () => void;
  disabled?: boolean;
  selected?: boolean;
  /** 32pt on desktop, for the actions at the end of a list row. */
  small?: boolean;
  size?: number;
  tint?: Tint;
  /** A strong count on the corner, such as pending reviews. */
  count?: number;
  class?: string;
}) {
  return (
    <Button
      accessibilityLabel={tr(p.label)}
      selected={p.selected}
      disabled={p.disabled}
      onPress={p.onPress}
      class={`relative w-11 h-11 ${p.small ? "md:w-8 md:h-8 rounded-md" : "md:w-9 md:h-9 rounded-lg"} items-center justify-center ${p.selected ? "bg-selected" : "hover:bg-accent active:bg-accent"} ${focusRing} disabled:opacity-40 ${p.class ?? ""}`}
    >
      <Icon name={p.icon} size={p.size ?? (p.small ? 15 : 16)} tint={p.tint} />
      {p.count ? (
        <View class="absolute top-1 right-1">
          <Count value={p.count} strong />
        </View>
      ) : null}
    </Button>
  );
}

/**
 * An inline confirmation for a step that cannot be undone: what happens, a way back,
 * and the danger action. `row` lays it out in one line on desktop, for list rows.
 */
export function Confirm(p: {
  text: Msg;
  keep: Msg;
  confirm?: Msg;
  icon?: IconName | null;
  busy?: boolean;
  row?: boolean;
  onKeep: () => void;
  onConfirm: () => void;
}) {
  const icon = p.icon === undefined ? "trash" : p.icon;
  return (
    <View
      class={`rounded-lg bg-danger-soft px-3 py-2.5 gap-2 ${p.row ? "md:flex-row md:items-center md:justify-between" : ""}`}
    >
      <View class={`flex-row items-center gap-2 ${p.row ? "flex-1 min-w-0" : ""}`}>
        <Icon name="alert" size={15} tint="destructive" />
        <Text role="alert" class="text-sm text-foreground flex-1">
          {tr(p.text)}
        </Text>
      </View>
      <View class="flex-row gap-2 justify-end">
        <Action label={p.keep} quiet onPress={p.onKeep} />
        <Action
          label={p.confirm ?? "Confirm delete"}
          danger
          icon={icon ?? undefined}
          disabled={p.busy}
          onPress={p.onConfirm}
        />
      </View>
    </View>
  );
}

/** A row step that asks first: its question, the way back, and the step itself (true when it worked). */
export type RowStep = { text: Msg; keep: Msg; run: () => Promise<boolean> };

/**
 * One hairline list row: a title, a muted line of detail, an optional figure and time,
 * then its actions (any `actions`, edit, undo and delete when given). Undo and delete
 * ask in the row first; the question closes when the step works.
 */
export function ItemRow(p: {
  title: string;
  meta: string;
  busy: boolean;
  /** Dims the row, for something already undone. */
  muted?: boolean;
  figure?: string;
  time?: string;
  actions?: JSX.Element;
  onEdit?: () => void;
  undo?: RowStep & { label: Msg };
  remove?: RowStep;
}) {
  const asking = signal<"undo" | "remove" | null>(null);
  const step = () => (asking() === "undo" ? p.undo : asking() === "remove" ? p.remove : undefined);
  const confirm = () => {
    void step()
      ?.run()
      .then((ok) => {
        if (ok) asking.set(null);
      });
  };
  return (
    <View class="border-b border-border">
      <View class="flex-row items-center gap-3 min-h-[60px] md:min-h-[52px] py-2 md:pl-3">
        <View class="flex-1 min-w-0 gap-0.5 md:flex-row md:items-center md:gap-6">
          <Text
            style={{ numberOfLines: 1 }}
            class={`text-[15px] md:text-sm font-medium ${p.muted ? "text-muted-foreground" : "text-foreground"} md:w-2/5 md:shrink-0`}
          >
            {p.title}
          </Text>
          {p.meta ? (
            <Text
              style={{ numberOfLines: 2 }}
              class="text-[13px] text-muted-foreground tabular-nums md:flex-1 min-w-0"
            >
              {p.meta}
            </Text>
          ) : null}
        </View>
        {p.figure || p.time ? (
          <View class="items-end gap-0.5 shrink-0">
            {p.figure ? (
              <Text
                class={`text-[15px] md:text-sm tabular-nums ${p.muted ? "text-muted-foreground" : "font-medium text-foreground"}`}
              >
                {p.figure}
              </Text>
            ) : null}
            {p.time ? (
              <Text class="text-[13px] tabular-nums text-muted-foreground">{p.time}</Text>
            ) : null}
          </View>
        ) : null}
        <View class="flex-row items-center md:gap-0.5">
          {p.actions}
          {p.onEdit ? (
            <IconButton
              small
              icon="pencil"
              label={["Edit %s", p.title]}
              disabled={p.busy}
              onPress={p.onEdit}
            />
          ) : null}
          {p.undo ? (
            <Action
              label="Undo"
              icon="undo"
              compact
              accessibilityLabel={p.undo.label}
              disabled={p.busy}
              onPress={() => asking.set("undo")}
            />
          ) : null}
          {p.remove ? (
            <IconButton
              small
              icon="trash"
              label={["Delete %s", p.title]}
              disabled={p.busy}
              onPress={() => asking.set("remove")}
            />
          ) : null}
        </View>
      </View>
      {step() ? (
        <View class="mb-3 md:mx-3">
          <Confirm
            row
            text={step()!.text}
            keep={step()!.keep}
            confirm={asking() === "undo" ? "Confirm undo" : undefined}
            icon={asking() === "undo" ? "undo" : undefined}
            busy={p.busy}
            onKeep={() => asking.set(null)}
            onConfirm={confirm}
          />
        </View>
      ) : null}
    </View>
  );
}

/** What happened to the last action: a quiet strip with a check, or a red one with the error. */
export function Feedback(p: { error: string; success: string }) {
  return (
    <View
      class={`flex-row items-center gap-2 rounded-lg px-3 py-2 ${p.error ? "bg-danger-soft" : "bg-secondary"}`}
      style={{ display: p.error || p.success ? "flex" : "none" }}
    >
      <Icon
        name={p.error ? "alert" : "check"}
        size={15}
        tint={p.error ? "destructive" : "foreground"}
      />
      <View class="flex-1 min-w-0">
        {p.error ? <Note error>{p.error}</Note> : null}
        {p.success && !p.error ? <Text class="text-sm text-foreground">{p.success}</Text> : null}
      </View>
    </View>
  );
}

/**
 * What the last action did, with a check (an alert when it `failed`), and its undo
 * while `onUndo` is given. Without an undo, `onDismiss` puts a close button there.
 */
export function UndoNotice(p: {
  text: string;
  detail?: Msg;
  failed?: boolean;
  undoLabel: Msg;
  busy: boolean;
  onUndo?: () => void;
  onDismiss?: () => void;
}) {
  return (
    <View class="flex-row flex-wrap items-center gap-x-3 gap-y-1 rounded-lg bg-secondary pl-3 pr-1.5 min-h-11 py-1">
      <Icon
        name={p.failed ? "alert" : "check"}
        size={15}
        tint={p.failed ? "destructive" : "foreground"}
      />
      <View class="flex-1 min-w-0 gap-0.5">
        <Text class="text-sm text-foreground">{p.text}</Text>
        {p.detail ? <Note>{tr(p.detail)}</Note> : null}
      </View>
      {p.onUndo ? (
        <Action label={p.undoLabel} icon="undo" quiet disabled={p.busy} onPress={p.onUndo} />
      ) : p.onDismiss ? (
        <Action
          label="Dismiss"
          accessibilityLabel="Dismiss summary"
          icon="x"
          quiet
          compact
          onPress={p.onDismiss}
        />
      ) : null}
    </View>
  );
}

/** A small count beside a nav item, tab or filter; tabular figures. */
export function Count(p: { value: number | string; strong?: boolean }) {
  return (
    <View
      class={`min-w-5 h-5 px-1.5 rounded-full items-center justify-center ${p.strong ? "bg-primary" : "bg-secondary"}`}
    >
      <Text
        class={`text-[11px] font-medium tabular-nums ${p.strong ? "text-primary-foreground" : "text-muted-foreground"}`}
      >
        {String(p.value)}
      </Text>
    </View>
  );
}

/**
 * A segmented filter: one rounded track, the chosen segment raised in card.
 * On phones it scrolls horizontally.
 */
export function Segments(p: {
  items: { value: string; label: string; count?: number }[];
  value: string;
  onChange: (v: string) => void;
  label?: Msg;
  /** The labels are the client's own wording; leave them off for names from the server. */
  fixed?: boolean;
}) {
  return (
    <Scroll horizontal scrollbar={false} class="max-w-full grow-0">
      <View
        accessibilityLabel={p.label ? tr(p.label) : undefined}
        class="flex-row gap-0.5 p-0.5 rounded-lg bg-secondary self-start"
      >
        <Each of={p.items}>
          {(item) => (
            <Button
              selected={p.value === item().value}
              onPress={() => p.onChange(item().value)}
              class={`min-h-9 md:min-h-8 px-3 flex-row gap-1.5 items-center rounded-md ${p.value === item().value ? "bg-card shadow-xs" : "bg-transparent hover:bg-card/60"} ${focusRing}`}
            >
              <Text
                class={`text-sm ${p.value === item().value ? "text-foreground font-medium" : "text-muted-foreground"}`}
              >
                {p.fixed ? t(item().label) : item().label}
              </Text>
              {item().count != null ? (
                <Text class="text-xs tabular-nums text-muted-foreground">
                  {String(item().count)}
                </Text>
              ) : null}
            </Button>
          )}
        </Each>
      </View>
    </Scroll>
  );
}

export function Field(p: {
  label: Msg;
  value: string;
  onChange: (text: string) => void;
  secret?: boolean;
  multiline?: boolean;
  placeholder?: Msg;
  numeric?: boolean;
  onSubmit?: () => void;
  autoFocus?: boolean;
}) {
  return (
    <View class="gap-1.5 min-w-0">
      <Text class="text-[13px] font-medium text-muted-foreground">{tr(p.label)}</Text>
      <Input
        accessibilityLabel={tr(p.label)}
        value={p.value}
        onChange={(e) => p.onChange(e.value)}
        masked={p.secret}
        autoCapitalize="none"
        autoCorrect={false}
        keyboardType={p.numeric ? "decimal-pad" : "default"}
        autoFocus={p.autoFocus}
        multiline={p.multiline}
        placeholder={p.placeholder ? tr(p.placeholder) : undefined}
        onSubmit={p.onSubmit}
        class={`min-h-11 md:min-h-10 rounded-lg border border-input bg-card px-3 py-2 text-[15px] text-foreground placeholder:text-muted-foreground ${p.numeric ? "tabular-nums" : ""} focus:border-ring focus:outline-2 focus:outline-ring/30`}
      />
    </View>
  );
}

/** A search input with a leading icon and an optional keyboard hint. */
export function Search(p: {
  label: Msg;
  value: string;
  onChange: (text: string) => void;
  placeholder?: Msg;
  hint?: Msg;
  onSubmit?: () => void;
}) {
  return (
    <View class="relative min-w-0 flex-1 md:flex-none md:w-72 justify-center">
      <View class="absolute left-3 z-10">
        <Icon name="search" size={15} />
      </View>
      <Input
        accessibilityLabel={tr(p.label)}
        value={p.value}
        onChange={(e) => p.onChange(e.value)}
        autoCapitalize="none"
        autoCorrect={false}
        placeholder={tr(p.placeholder ?? p.label)}
        onSubmit={p.onSubmit}
        class="min-h-11 md:min-h-9 rounded-lg border border-input bg-card pl-9 pr-12 py-1.5 text-[15px] md:text-sm text-foreground placeholder:text-muted-foreground focus:border-ring focus:outline-2 focus:outline-ring/30"
      />
      {p.hint ? (
        <View class="hidden md:flex absolute right-2 px-1.5 rounded border border-border bg-background">
          <Text class="text-[11px] text-muted-foreground">{tr(p.hint)}</Text>
        </View>
      ) : null}
    </View>
  );
}

/** Screen title with an optional quiet count or subtitle beside it. */
export function Heading(p: { title: Msg; detail?: string }) {
  return (
    <View class="flex-row items-baseline gap-3 min-w-0">
      <Text
        role="header"
        class="text-[22px] md:text-2xl font-semibold tracking-tight text-foreground"
      >
        {tr(p.title)}
      </Text>
      {p.detail ? <Text class="text-sm text-muted-foreground tabular-nums">{p.detail}</Text> : null}
    </View>
  );
}

/** A section label inside a screen: small, medium weight, never uppercase. */
export function Subheading(p: { title: Msg; detail?: string }) {
  return (
    <View class="flex-row items-baseline gap-2">
      <Text role="header" class="text-sm font-semibold text-foreground">
        {tr(p.title)}
      </Text>
      {p.detail ? (
        <Text class="text-[13px] text-muted-foreground tabular-nums">{p.detail}</Text>
      ) : null}
    </View>
  );
}

/** A bordered surface for one grouped object (the ruler, a review diff). */
export function Surface(p: { children?: JSX.Element; class?: string }) {
  return (
    <View class={`rounded-xl border border-border bg-card ${p.class ?? "p-4"}`}>{p.children}</View>
  );
}

export function Note(p: { children?: JSX.Element; error?: boolean }) {
  return (
    <Text
      role={p.error ? "alert" : "text"}
      class={`text-sm leading-5 ${p.error ? "text-destructive" : "text-muted-foreground"}`}
    >
      {p.children}
    </Text>
  );
}

/** Empty state: what will appear here and how to add the first one. */
export function Empty(p: {
  title: Msg;
  detail?: Msg;
  children?: JSX.Element;
  /** Drop the closing hairline when the empty state is not ending a list. */
  plain?: boolean;
}) {
  return (
    <View
      class={
        p.plain ? "py-10 items-center gap-2" : "py-10 items-center gap-2 border-b border-border"
      }
    >
      <Text class="text-[15px] font-medium text-foreground">{tr(p.title)}</Text>
      {p.detail ? (
        <Text class="text-sm text-muted-foreground text-center max-w-sm">{tr(p.detail)}</Text>
      ) : null}
      {p.children}
    </View>
  );
}

export function Choice(p: {
  label: Msg;
  value: string;
  /** `fixed` marks the client's own wording; other titles come from the server and stay as they are. */
  items: { value: string; title: string; fixed?: boolean }[];
  onChange: (value: string) => void;
  /** Every title is the client's own wording. */
  fixed?: boolean;
}) {
  const shown = (i: { title: string; fixed?: boolean }) =>
    p.fixed || i.fixed ? t(i.title) : i.title;
  return (
    <View class="gap-1.5">
      <Text class="text-[13px] font-medium text-muted-foreground">{tr(p.label)}</Text>
      <Select
        accessibilityLabel={tr(p.label)}
        searchable
        searchAccessibilityLabel={t("Search %s", tr(p.label))}
        value={p.value || null}
        items={p.items.map((i) => ({ ...i, title: shown(i) }))}
        onChange={(e) => p.onChange(e.value ?? "")}
        trigger={
          <View class="min-h-11 md:min-h-10 flex-row items-center justify-between gap-2 border border-input bg-card rounded-lg px-3 py-2">
            <Text class="text-[15px] text-foreground flex-1 min-w-0">
              {(() => {
                const chosen = p.items.find((i) => i.value === p.value);
                return chosen ? shown(chosen) : t("Choose…");
              })()}
            </Text>
            <Icon name="chevron-down" size={14} />
          </View>
        }
        popupClass="bg-popover border border-border rounded-xl p-1.5 shadow-lg"
        itemClass="min-h-10 px-3 py-2 rounded-md focus:bg-accent selected:bg-selected"
        searchClass="m-1 px-3 py-2 rounded-lg border border-input text-foreground"
        empty={<Note>{t("No matches.")}</Note>}
      />
    </View>
  );
}

export function Panel(p: {
  open: boolean;
  title: Msg;
  onClose: () => void;
  children?: JSX.Element;
  footer?: JSX.Element;
  busy?: boolean;
}) {
  return (
    <Sheet
      open={p.open}
      side="right"
      closeOnEscape={!p.busy}
      closeOnBackdropPress={!p.busy}
      onOpenChange={(e) => {
        if (!e.open && !p.busy) p.onClose();
      }}
      backdropClass="bg-black/20"
      popupClass="w-full md:w-[440px] h-full bg-card md:border-l md:border-border shadow-xl"
    >
      <View class="flex-1 min-h-0">
        <View class="flex-row items-center justify-between gap-3 pl-5 pr-3 py-3 border-b border-border">
          <View class="flex-1 min-w-0">
            <Text role="header" class="text-[17px] font-semibold text-foreground">
              {tr(p.title)}
            </Text>
          </View>
          <IconButton
            icon="x"
            label="Close"
            tint="foreground"
            disabled={p.busy}
            onPress={p.onClose}
          />
        </View>
        <Scroll class="flex-1">
          <View class="p-5 gap-5">{p.children}</View>
        </Scroll>
        {p.footer ? (
          <View class="px-5 py-4 border-t border-border bg-card gap-2">
            {p.footer}
            <View class="pb-[env(safe-area-inset-bottom)]" />
          </View>
        ) : null}
      </View>
    </Sheet>
  );
}

export function Toggle(p: {
  label: Msg;
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <Checkbox
      accessibilityLabel={tr(p.label)}
      checked={p.checked}
      disabled={p.disabled}
      onChange={(e) => p.onChange(e.checked)}
      class={`flex-row items-center gap-3 min-h-11 rounded-md ${focusRing} disabled:opacity-40`}
      indicatorClass="w-[18px] h-[18px] items-center justify-center border border-input bg-card rounded-[5px] checked:bg-foreground checked:border-foreground"
      indicator={p.checked ? <Icon name="check" size={13} tint="background" /> : null}
    >
      <Text style={{ numberOfLines: 2 }} class="flex-1 min-w-0 text-[15px] text-foreground">
        {tr(p.label)}
      </Text>
    </Checkbox>
  );
}

export function DateField(p: {
  label: Msg;
  value: string;
  onChange: (v: string) => void;
  optional?: boolean;
  emptyLabel?: Msg;
}) {
  return (
    <View class="gap-1.5">
      <Text class="text-[13px] font-medium text-muted-foreground">{tr(p.label)}</Text>
      <DatePicker
        accessibilityLabel={tr(p.label)}
        value={p.value || null}
        onChange={(e) => p.onChange(typeof e.value === "string" ? e.value : "")}
        trigger={
          <View class="min-h-11 md:min-h-10 flex-row items-center gap-2 border border-input bg-card rounded-lg px-3 py-2">
            <Icon name="calendar" size={15} />
            <Text class="text-[15px] text-foreground tabular-nums">
              {p.value
                ? isNever(p.value)
                  ? t("Never")
                  : shortDate(p.value)
                : p.optional
                  ? tr(p.emptyLabel ?? "No date")
                  : t("Choose date")}
            </Text>
          </View>
        }
        popupClass="bg-popover border border-border p-3 rounded-xl shadow-lg"
        calendarClass="gap-2"
        headerClass="flex-row justify-between items-center p-1"
        bodyClass="gap-1"
        rowClass="flex-row justify-between"
        itemClass="group w-10 h-10 items-center justify-center rounded-md hover:bg-accent selected:bg-foreground focus:bg-accent"
        previousAccessibilityLabel={t("Previous month")}
        nextAccessibilityLabel={t("Next month")}
        renderItem={(item) => (
          <Text class="text-[13px] tabular-nums text-foreground group-selected:text-background group-data-outside:text-muted-foreground">
            {item.kind === "previous"
              ? t("Prev")
              : item.kind === "next"
                ? t("Next")
                : item.kind === "weekday"
                  ? dateLocale()
                    ? formatDate(new Date(2023, 0, 1 + item.value, 12), { weekday: "short" })
                    : ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][item.value]
                  : item.kind === "monthToggle" || item.kind === "month"
                    ? formatDate(new Date(item.year, item.value - 1, 1), { month: "short" })
                    : String(item.value)}
          </Text>
        )}
        monthClass="gap-2"
      />
    </View>
  );
}
/** The colour of a due date `days` away: destructive when overdue, amber within `soon` days, muted after or with no date. */
export function dueTone(days: number | null, soon: number): string {
  const level = dueLevel(days, soon);
  return level === "overdue"
    ? "text-destructive"
    : level === "soon"
      ? "text-due"
      : "text-muted-foreground";
}
/** Due text, coloured by `dueTone`. */
export function Due(p: { value?: string | null; soon?: DueKind }) {
  const soon = () => dueSoon(p.soon ?? "stock");
  return (
    <Text class={`text-[13px] tabular-nums ${dueTone(dueDays(p.value), soon())}`}>
      {dueLabel(p.value, soon())}
    </Text>
  );
}
/** Underlined tabs for switching views inside a screen or sheet. */
export function Tabs(p: { items: string[]; value: string; onChange: (v: string) => void }) {
  return (
    <Scroll horizontal scrollbar={false} class="grow-0">
      <View class="flex-row gap-5 border-b border-border">
        <Each of={p.items}>
          {(item) => (
            <Button
              selected={p.value === item()}
              onPress={() => p.onChange(item())}
              class={`min-h-11 md:min-h-10 justify-center ${focusRing}`}
              style={{
                borderBottomWidth: 2,
                borderBottomColor: p.value === item() ? token("foreground") : "transparent",
              }}
            >
              <Text
                class={`text-sm ${p.value === item() ? "font-medium text-foreground" : "text-muted-foreground"}`}
              >
                {t(item())}
              </Text>
            </Button>
          )}
        </Each>
      </View>
    </Scroll>
  );
}
