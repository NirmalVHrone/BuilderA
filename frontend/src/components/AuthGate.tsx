"use client";

import { Bot } from "lucide-react";
import { createContext, FormEvent, ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { api, AUTH_REQUIRED, setToken, User } from "@/lib/api";
import { Button, ErrorText, Input, Label, Spinner } from "./ui";

interface AuthApi {
  user: User | null;
  authEnabled: boolean;
  refresh: () => void;
  signOut: () => void;
}

const AuthContext = createContext<AuthApi>({ user: null, authEnabled: false, refresh: () => {}, signOut: () => {} });
export const useAuth = () => useContext(AuthContext);

function SignIn({ onDone }: { onDone: () => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api.login(email, password);
      setToken(r.token);
      onDone();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-zinc-50 p-4 dark:bg-zinc-950">
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-2xl border border-zinc-200 bg-white p-6 shadow-sm dark:border-zinc-800 dark:bg-zinc-900">
        <div className="flex items-center gap-2">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-600 text-white">
            <Bot size={18} />
          </div>
          <div>
            <h1 className="font-semibold">Sign in to Agent Builder</h1>
            <p className="text-xs text-zinc-500">Ask your admin for an account.</p>
          </div>
        </div>
        <div>
          <Label>Email</Label>
          <Input type="email" required autoFocus autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>
        <div>
          <Label>Password</Label>
          <Input type="password" required autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        <ErrorText error={error} />
        <Button type="submit" className="w-full" disabled={busy}>
          {busy && <Spinner size={14} />} Sign in
        </Button>
      </form>
    </div>
  );
}

/** Shows a sign-in screen when login is turned on and there is no valid session. */
export function AuthGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<{ loaded: boolean; enabled: boolean; user: User | null }>({ loaded: false, enabled: false, user: null });

  const refresh = useCallback(() => {
    api
      .authStatus()
      .then((s) => setState({ loaded: true, enabled: s.auth_enabled, user: s.user }))
      .catch(() => setState((p) => ({ ...p, loaded: true })));
  }, []);

  useEffect(() => {
    refresh();
    const onAuth = () => {
      setToken(null);
      refresh();
    };
    window.addEventListener(AUTH_REQUIRED, onAuth);
    return () => window.removeEventListener(AUTH_REQUIRED, onAuth);
  }, [refresh]);

  const signOut = useCallback(() => {
    api.logout().catch(() => {});
    setToken(null);
    setState((p) => ({ ...p, user: null }));
  }, []);

  if (!state.loaded) return null;
  const needsLogin = state.enabled && !state.user;
  return (
    <AuthContext.Provider value={{ user: state.user, authEnabled: state.enabled, refresh, signOut }}>
      {needsLogin ? <SignIn onDone={() => (refresh(), window.location.reload())} /> : children}
    </AuthContext.Provider>
  );
}
