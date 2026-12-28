import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useSyncExternalStore,
} from "react";
import { api, invalidateApiCache } from "../api";

/**
 * One shared dashboard query for the whole app.
 *
 * The shell needs the youth profile for the avatar, the dashboard page needs
 * the full payload, and profile/activity/points pages reuse the same data.
 * Keeping it in a tiny external store means they share a single request and
 * navigation between those pages can render immediately from the last result
 * while a background refresh runs when needed.
 *
 * Results are keyed by the signed-in user so switching accounts in the same
 * tab can never flash the previous player's dashboard.
 */
type DashboardState = {
  data: any | null;
  error: string;
  loading: boolean;
  owner: string;
};

const EMPTY_STATE: DashboardState = {
  data: null,
  error: "",
  loading: false,
  owner: "",
};
const DASHBOARD_FRESH_MS = 30000;

export const DashboardIdentityContext = createContext("");

let state: DashboardState = EMPTY_STATE;
let inFlight: { owner: string; promise: Promise<void> } | null = null;
let loadedAt = 0;
let mutationEpoch = 0;
let requestToken = 0;
let installedListeners = false;
const listeners = new Set<() => void>();

function emit(next: DashboardState) {
  state = next;
  listeners.forEach((listener) => listener());
}

function installGlobalListeners() {
  if (installedListeners || typeof window === "undefined") return;
  installedListeners = true;
  window.addEventListener("yq-api-mutated", () => {
    loadedAt = 0;
    mutationEpoch += 1;
  });
}

async function loadDashboard(owner: string, force: boolean): Promise<void> {
  installGlobalListeners();
  if (inFlight && inFlight.owner === owner) return inFlight.promise;
  if (
    !force &&
    state.owner === owner &&
    state.data &&
    Date.now() - loadedAt < DASHBOARD_FRESH_MS
  )
    return;
  const startedEpoch = mutationEpoch;
  const token = ++requestToken;
  if (state.owner !== owner || !state.data) {
    emit({ data: null, error: "", loading: true, owner });
  }
  const promise = api<any>("/dashboard/")
    .then((data) => {
      if (token !== requestToken) return;
      loadedAt = startedEpoch === mutationEpoch ? Date.now() : 0;
      emit({ data, error: "", loading: false, owner });
    })
    .catch((error) => {
      if (token !== requestToken) return;
      emit({
        data: state.owner === owner ? state.data : null,
        error:
          error instanceof Error
            ? error.message
            : "Unable to load your dashboard.",
        loading: false,
        owner,
      });
    })
    .finally(() => {
      if (inFlight?.promise === promise) inFlight = null;
    });
  inFlight = { owner, promise };
  return promise;
}

export function refreshDashboardData(owner = state.owner): Promise<void> {
  mutationEpoch += 1;
  loadedAt = 0;
  invalidateApiCache();
  return loadDashboard(owner, true);
}

export function updateDashboardData(updater: (previous: any) => any) {
  if (!state.data) return;
  emit({ ...state, data: updater(state.data) });
}

export function invalidateDashboardData() {
  loadedAt = 0;
  mutationEpoch += 1;
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function getSnapshot() {
  return state;
}

export function useDashboardData(enabled = true) {
  const owner = useContext(DashboardIdentityContext);
  const snapshot = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
  const current = snapshot.owner === owner ? snapshot : EMPTY_STATE;
  useEffect(() => {
    if (enabled) void loadDashboard(owner, false);
  }, [enabled, owner]);
  const refresh = useCallback(() => {
    mutationEpoch += 1;
    loadedAt = 0;
    invalidateApiCache();
    return loadDashboard(owner, true);
  }, [owner]);
  return {
    data: current.data,
    error: current.error,
    loading: current.loading,
    refresh,
  };
}
