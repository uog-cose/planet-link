import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { LogOut, ShieldAlert } from "lucide-react";
import { api, setClientAuthenticated } from "../../../api";
import type { User } from "../../../types";
import { Shell } from "../../../components/layout/Shell";
import "./frozen-account.css";

type FrozenWarning = {
  title: string;
  message: string;
  restorativeStatus?: string | null;
};

type RestrictionState = {
  locked: boolean;
  restriction?: FrozenWarning;
};

export function YouthAccessGate({
  auth,
  setAuth,
}: {
  auth: User;
  setAuth: (user: User | null) => void;
}) {
  const navigate = useNavigate();
  const [ready, setReady] = useState(false);
  const [warning, setWarning] = useState<FrozenWarning | null>(null);
  const [signingOut, setSigningOut] = useState(false);

  const check = useCallback(async () => {
    try {
      const result = await api<RestrictionState>("/behaviour/restriction/");
      setWarning(result.locked && result.restriction ? result.restriction : null);
    } catch {
      // Transient failures keep the current lock state; session expiry is
      // handled by the API client and auth shell.
    } finally {
      setReady(true);
    }
  }, []);

  useEffect(() => {
    setReady(false);
    setWarning(null);
    void check();
  }, [auth.username, check]);

  const locked = Boolean(warning);
  useEffect(() => {
    const onApiError = (event: Event) => {
      const status = Number(
        (event as CustomEvent<{ status?: number }>).detail?.status || 0,
      );
      if (status === 423) void check();
    };
    const onActivity = () => void check();
    const onVisible = () => {
      if (document.visibilityState === "visible") void check();
    };
    window.addEventListener("yq-api-error", onApiError);
    window.addEventListener("yq-notification-received", onActivity);
    window.addEventListener("yq-api-mutated", onActivity);
    window.addEventListener("focus", onVisible);
    document.addEventListener("visibilitychange", onVisible);
    const timer = window.setInterval(() => {
      if (document.visibilityState !== "hidden") void check();
    }, locked ? 2500 : 10000);
    return () => {
      window.removeEventListener("yq-api-error", onApiError);
      window.removeEventListener("yq-notification-received", onActivity);
      window.removeEventListener("yq-api-mutated", onActivity);
      window.removeEventListener("focus", onVisible);
      document.removeEventListener("visibilitychange", onVisible);
      window.clearInterval(timer);
    };
  }, [check, locked]);

  useEffect(() => {
    document.body.classList.toggle("yq-frozen-locked", locked);
    return () => document.body.classList.remove("yq-frozen-locked");
  }, [locked]);

  const signOut = async () => {
    if (signingOut) return;
    setSigningOut(true);
    await api("/auth/logout/", { method: "POST" }).catch(() => {});
    setClientAuthenticated(false);
    setAuth(null);
    navigate("/login", { replace: true });
  };

  if (!ready) {
    return <div className="frozen-account-page frozen-account-loading" aria-busy="true" />;
  }

  if (warning) {
    return (
      <main
        className="frozen-account-page"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="frozen-account-title"
        aria-describedby="frozen-account-message"
      >
        <section className="frozen-account-card">
          <span className="frozen-account-icon" aria-hidden="true">
            <ShieldAlert size={36} />
          </span>
          <h1 id="frozen-account-title">{warning.title}</h1>
          <p id="frozen-account-message">{warning.message}</p>
          {warning.restorativeStatus === "completed" && (
            <p className="frozen-account-note">
              1-to-1 completed — ask a youth worker to unlock your account.
            </p>
          )}
          <button
            type="button"
            className="frozen-account-signout"
            disabled={signingOut}
            onClick={() => void signOut()}
          >
            <LogOut size={15} />
            {signingOut ? "Signing out…" : "Sign out"}
          </button>
        </section>
      </main>
    );
  }

  return <Shell auth={auth} setAuth={setAuth} />;
}
