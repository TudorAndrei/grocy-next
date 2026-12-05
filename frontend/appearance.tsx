import { setColorScheme, signal } from "nsh";
import { recall, remember, storageKeys } from "./storage";
import { Segments } from "./ui";

/* Light, Dark or System. The tokens live in theme.json (`light` and `dark`). */
export type Appearance = "System" | "Light" | "Dark";
const choices: Appearance[] = ["System", "Light", "Dark"];
export const appearance = signal<Appearance>("System");

/** Maps a stored value to a choice; unknown values mean System. */
export function readAppearance(value: string | null): Appearance {
  return choices.find((c) => c.toLowerCase() === value) ?? "System";
}

function apply(choice: Appearance) {
  appearance.set(choice);
  setColorScheme(choice === "System" ? "system" : choice === "Dark" ? "dark" : "light");
}
/** Applies a choice at once and remembers it on this device. */
function chooseAppearance(choice: Appearance) {
  apply(choice);
  void remember(storageKeys.appearance, choice.toLowerCase());
}

let restored = false;
/** Reads the saved choice once; call it when the app starts. */
export function restoreAppearance() {
  if (restored) return;
  restored = true;
  void recall(storageKeys.appearance).then((value) => apply(readAppearance(value)));
}

/** A Light / Dark / System control for Settings. */
export function AppearanceChoice() {
  return (
    <Segments
      label="Appearance"
      items={choices.map((c) => ({ value: c, label: c }))}
      fixed
      value={appearance()}
      onChange={(v) => chooseAppearance(v as Appearance)}
    />
  );
}
