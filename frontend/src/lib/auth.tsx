import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api, getToken, onUnauthorized, setToken } from './api';
import type { LoginResponse, Me } from './types';

interface AuthState {
  user: Me | null;
  /** true while the stored session is being checked on start-up */
  checking: boolean;
  signIn: (identifier: string, password: string) => Promise<Me>;
  acceptSession: (response: LoginResponse) => Me;
  signOut: () => void;
  refreshUser: () => Promise<Me | null>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Me | null>(null);
  const [checking, setChecking] = useState<boolean>(() => Boolean(getToken()));

  const signOut = useCallback(() => {
    setToken(null);
    setUser(null);
  }, []);

  const refreshUser = useCallback(async () => {
    if (!getToken()) {
      setUser(null);
      return null;
    }
    const me = await api.get<Me>('/api/v1/auth/me');
    setUser(me);
    return me;
  }, []);

  useEffect(() => onUnauthorized(signOut), [signOut]);

  useEffect(() => {
    if (!getToken()) return;
    let active = true;
    api
      .get<Me>('/api/v1/auth/me')
      .then((me) => active && setUser(me))
      .catch((err: { status?: number }) => {
        // Keep the token when the server is merely unreachable; drop it when rejected.
        if (active && err.status && err.status >= 400 && err.status < 500) signOut();
      })
      .finally(() => active && setChecking(false));
    return () => {
      active = false;
    };
  }, [signOut]);

  const acceptSession = useCallback((response: LoginResponse) => {
    setToken(response.access_token);
    setUser(response.user);
    setChecking(false);
    return response.user;
  }, []);

  const signIn = useCallback(
    async (identifier: string, password: string) => {
      const response = await api.post<LoginResponse>('/api/v1/auth/login', { identifier, password });
      return acceptSession(response);
    },
    [acceptSession],
  );

  const value = useMemo(
    () => ({ user, checking, signIn, acceptSession, signOut, refreshUser }),
    [user, checking, signIn, acceptSession, signOut, refreshUser],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>');
  return ctx;
}
