import { colorScheme, setColorScheme, signal, Storage } from "nsh";
import { Segments } from "./ui";

/* Light, Dark or System. The tokens live in theme.json (`light` and `dark`). */
export type Appearance = "System" | "Light" | "Dark";
const key = "grocy.appearance";
const choices: Appearance[] = ["System", "Light", "Dark"];
export const appearance = signal<Appearance>("System");

/** Maps a stored value to a choice; unknown values mean System. */
export function readAppearance(value: string | null): Appearance {
  return choices.find((c) => c.toLowerCase() === value) ?? "System";
}

/** Applies a choice at once and remembers it on this device. */
export function chooseAppearance(choice: Appearance) {
  appearance.set(choice);
  setColorScheme(choice === "System" ? "system" : choice === "Dark" ? "dark" : "light");
  void Storage.setItem(key, choice.toLowerCase()).catch(() => {});
}

let restored = false;
/** Reads the saved choice once; call it when the app starts. */
export function restoreAppearance() {
  if (restored) return;
  restored = true;
  void Storage.getItem(key)
    .then((value) => {
      const choice = readAppearance(value);
      appearance.set(choice);
      setColorScheme(choice === "System" ? "system" : choice === "Dark" ? "dark" : "light");
    })
    .catch(() => {});
}

/** The scheme in use now, for screens that need to know (`"light"` or `"dark"`). */
export const activeScheme = colorScheme;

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
