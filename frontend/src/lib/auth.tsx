import { useEffect, type ReactNode } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { onUnauthorized } from './api';
import { useAuthStore } from '../store/authStore';

/** Restores the saved session once and signs out when the API answers 401. */
export function AuthProvider({ children }: { children: ReactNode }) {
  useEffect(() => {
    const { restoreSession, signOut } = useAuthStore.getState();
    void restoreSession();
    return onUnauthorized(signOut);
  }, []);
  return <>{children}</>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth() {
  return useAuthStore(
    useShallow((s) => ({
      user: s.user,
      checking: s.checking,
      signIn: s.signIn,
      acceptSession: s.acceptSession,
      signOut: s.signOut,
      refreshUser: s.refreshUser,
    })),
  );
}
