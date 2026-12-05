import type { IconName } from "./ui";

/** Every page of the workspace. */
export type Page =
  | "Overview"
  | "Stock"
  | "Shopping"
  | "Meals"
  | "Chores"
  | "Batch"
  | "Journal"
  | "Review"
  | "Settings";
/** The four primary destinations: the phone tab bar and the top of the desktop rail. */
export const primaryPages: { name: Page; icon: IconName }[] = [
  { name: "Stock", icon: "package" },
  { name: "Shopping", icon: "cart" },
  { name: "Meals", icon: "utensils" },
  { name: "Chores", icon: "circle-check" },
];

/** Batch booking modes, with the stock action each one books. */
export const batchModes = {
  Purchase: "add",
  Consume: "consume",
  Open: "open",
  Inventory: "inventory",
} as const;
export type BatchMode = keyof typeof batchModes;
