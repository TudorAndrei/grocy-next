import { effect, network, Text, View } from "nsh";
import type { Api } from "./api";
import { pending, rejected, stale } from "./offline";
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

/**
 * A small status line for the shopping screen:
 * `<OfflineIndicator api={p.api} />`. It replays the queue when the device is back
 * online and offers a manual Sync action.
 */
const label = () => offlineLabel(pending(), !network().online || stale());

export function OfflineIndicator(p: { api: Api }) {
  effect(() => {
    if (network().online && pending() > 0) void p.api.sync().catch(() => {});
  });

  return (
    <View class="gap-2" style={{ display: label() || rejected() ? "flex" : "none" }}>
      <View class="flex-row items-center justify-between gap-3 min-h-11 px-3 rounded-lg bg-saffron-soft">
        <Text class="flex-1 text-[13px] font-medium text-due">{label()}</Text>
        {pending() > 0 ? (
          <Action
            label="Sync now"
            compact
            quiet
            onPress={() => void p.api.sync().catch(() => {})}
          />
        ) : null}
      </View>
      {rejected() ? (
        <Text class="text-[13px] text-destructive">{`The server refused a saved change: ${rejected()}`}</Text>
      ) : null}
    </View>
  );
}
