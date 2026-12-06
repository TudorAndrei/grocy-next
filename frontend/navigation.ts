import type { IconName } from "./ui";

type PageEntry = {
  name: string;
  icon: IconName;
  /**
   * Where the desktop rail shows it: `home` and `primary` at the top (primary pages are
   * also the phone tab bar), `tool` below them, `corner` at the bottom.
   */
  place: "home" | "primary" | "tool" | "corner";
  /** Also an icon in the phone header (Overview is the header's mark). */
  phoneHeader?: boolean;
  /** A line under its rail item. */
  hint?: string;
  /** The phone header label while the page has a count. */
  countLabel?: string;
  /** Its rail count is saffron: reserved for assistant changes waiting in Review. */
  strong?: boolean;
};
/** Every page of the workspace, in rail order. */
export const pages = [
  { name: "Overview", icon: "house", place: "home" },
  { name: "Stock", icon: "package", place: "primary" },
  { name: "Shopping", icon: "cart", place: "primary" },
  { name: "Meals", icon: "utensils", place: "primary" },
  { name: "Chores", icon: "circle-check", place: "primary" },
  {
    name: "Batch",
    icon: "scan",
    place: "tool",
    phoneHeader: true,
    hint: "Purchase, consume, open, or count several products.",
  },
  { name: "Journal", icon: "calendar", place: "tool" },
  {
    name: "Review",
    icon: "inbox",
    place: "corner",
    phoneHeader: true,
    countLabel: "Review, %s pending",
    strong: true,
  },
  { name: "Settings", icon: "settings", place: "corner", phoneHeader: true },
] as const satisfies readonly PageEntry[];
export type Page = (typeof pages)[number]["name"];
/** The pages a rail section or the phone header shows. */
export const pagesIn = (test: (page: PageEntry) => boolean): (PageEntry & { name: Page })[] =>
  (pages as readonly PageEntry[]).filter(test) as (PageEntry & { name: Page })[];

/** Batch booking modes, with the stock action each one books. */
export const batchModes = {
  Purchase: "add",
  Consume: "consume",
  Open: "open",
  Inventory: "inventory",
} as const;
export type BatchMode = keyof typeof batchModes;
