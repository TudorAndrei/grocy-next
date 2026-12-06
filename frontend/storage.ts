import { Storage } from "nsh";

/** Every key this client writes to NSH Storage on the device. */
export const storageKeys = {
  server: "grocy.server",
  appearance: "grocy.appearance",
  queue: "grocy.offline.queue",
  /** Followed by the server address and the read's path. */
  cache: "grocy.offline.cache:",
} as const;

/*
 * Remembered choices are a convenience: when the device refuses storage, the app
 * keeps working with its defaults, so these two never fail.
 */
export async function recall(key: string): Promise<string | null> {
  try {
    return await Storage.getItem(key);
  } catch {
    return null;
  }
}
export async function remember(key: string, value: string): Promise<void> {
  await Storage.setItem(key, value).catch(() => {});
}
