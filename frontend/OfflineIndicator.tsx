import { effect, network, signal, Text, View } from "nsh";
import type { Api } from "./api";
import { Action } from "./ui";
import { t, tn } from "./i18n";

/** The text of the indicator, or "" when nothing is offline or waiting. */
export function offlineLabel(count: number, offline: boolean): string {
  if (!count && !offline) return "";
  if (offline) {
    return count
      ? tn("Offline — %s change pending", "Offline — %s changes pending", count, count)
      : t("Offline — showing saved lists");
  }
  return tn("%s change pending", "%s changes pending", count, count);
}

/** A status line for the shopping screen. It replays the queue when the device is back online and offers Sync now. */
export function OfflineIndicator(p: { api: Api }) {
  const { pending, rejected, stale } = p.api.offline;
  const label = () => offlineLabel(pending(), !network().online || stale());
  const unreachable = signal(false);
  effect(() => {
    // The pending count stays on screen, so an automatic replay that cannot reach the server needs no message.
    if (network().online && pending() > 0) void p.api.sync().catch(() => {});
  });
  async function syncNow() {
    unreachable.set(false);
    const result = await p.api.sync();
    unreachable.set(result.remaining > 0 && result.sent === 0);
  }

  return (
    <View class="gap-2" style={{ display: label() || rejected() ? "flex" : "none" }}>
      <View class="flex-row items-center justify-between gap-3 min-h-11 px-3 rounded-lg bg-saffron-soft">
        <Text class="flex-1 text-[13px] font-medium text-due">{label()}</Text>
        {pending() > 0 ? (
          <Action label="Sync now" compact quiet onPress={() => void syncNow()} />
        ) : null}
      </View>
      {unreachable() && pending() > 0 ? (
        <Text class="text-[13px] text-destructive">
          {t("The server is still unreachable. Your changes stay saved on this device.")}
        </Text>
      ) : null}
      {rejected() ? (
        <Text class="text-[13px] text-destructive">
          {t("The server refused a saved change: %s", rejected())}
        </Text>
      ) : null}
    </View>
  );
}
