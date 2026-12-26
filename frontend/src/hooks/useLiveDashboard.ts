import { useEffect, useRef } from "react";
import { invalidateApiCache } from "../api";
import { CONFIG } from "../config";
import { onIdle } from "../utils/idle";

function buildUrl(scope: string, instanceId?: string) {
  const url = new URL(`${CONFIG.apiUrl}/live/events/`, window.location.origin);
  url.searchParams.set("scope", scope);
  if (instanceId) url.searchParams.set("instanceId", instanceId);
  return url.toString();
}

export function useLiveDashboard(
  scope: "public" | "dashboard",
  refresh: () => void,
  instanceId?: string,
  enabled = true,
) {
  const refreshRef = useRef(refresh);
  refreshRef.current = refresh;
  useEffect(() => {
    if (!enabled) return;
    let poll: number | undefined;
    let disposed = false;
    let source: EventSource | undefined;
    const stopPoll = () => {
      if (poll !== undefined) {
        window.clearInterval(poll);
        poll = undefined;
      }
    };
    const triggerRefresh = () => {
      // Live updates must not reuse a short-lived GET response from before the event.
      invalidateApiCache();
      refreshRef.current();
    };
    const startPoll = () => {
      if (poll === undefined)
        poll = window.setInterval(() => {
          if (document.visibilityState !== "hidden") triggerRefresh();
        }, 10000);
    };
    const connect = () => {
      if (disposed) return;
      try {
        source = new EventSource(buildUrl(scope, instanceId), {
          withCredentials: true,
        });
        source.onopen = stopPoll;
        source.addEventListener("dashboard-changed", triggerRefresh);
        source.addEventListener("programme-unavailable", triggerRefresh);
        source.onerror = startPoll;
      } catch {
        startPoll();
      }
    };
    // Let the initial page request finish before opening a long-lived stream.
    const cancelInitial = onIdle(connect, 1000);
    return () => {
      disposed = true;
      cancelInitial();
      stopPoll();
      source?.close();
    };
  }, [scope, instanceId, enabled]);
}
