import {
  type ReactNode,
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from 'react';

import { setAccessToken, setUnauthorizedHandler } from '../api/client';
import {
  type SessionResponse,
  type UserSummary,
  fetchMe,
  logoutSession,
  refreshSession,
} from '../api/endpoints';

interface AuthContextValue {
  user: UserSummary | null;
  bootstrapping: boolean;
  bootstrapAttempted: boolean;
  bootstrapSession: () => Promise<UserSummary | null>;
  loginWithSession: (session: SessionResponse) => void;
  refreshUser: () => Promise<UserSummary | null>;
  logout: () => Promise<void>;
  clearLocalSession: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserSummary | null>(null);
  const [bootstrapping, setBootstrapping] = useState(false);
  const [bootstrapAttempted, setBootstrapAttempted] = useState(false);

  const clearLocalSession = useCallback(() => {
    setAccessToken(null);
    setUser(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setAccessToken(null);
      setUser(null);
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  const bootstrapSession = useCallback(async () => {
    if (user) {
      return user;
    }
    if (bootstrapAttempted) {
      return null;
    }
    setBootstrapping(true);
    try {
      const refreshed = await refreshSession();
      setAccessToken(refreshed.access_token);
      setUser(refreshed.user);
      return refreshed.user;
    } catch {
      setAccessToken(null);
      setUser(null);
      return null;
    } finally {
      setBootstrapping(false);
      setBootstrapAttempted(true);
    }
  }, [user, bootstrapAttempted]);

  const loginWithSession = useCallback((session: SessionResponse) => {
    setAccessToken(session.access_token);
    setUser(session.user);
    setBootstrapAttempted(true);
  }, []);

  const refreshUser = useCallback(async () => {
    try {
      const me = await fetchMe();
      setUser(me);
      return me;
    } catch {
      return null;
    }
  }, []);

  const logout = useCallback(async () => {
    try {
      await logoutSession();
    } catch {
      // Clear local session regardless of server logout errors.
    } finally {
      setAccessToken(null);
      setUser(null);
    }
  }, []);

  const value = useMemo(
    () => ({
      user,
      bootstrapping,
      bootstrapAttempted,
      bootstrapSession,
      loginWithSession,
      refreshUser,
      logout,
      clearLocalSession,
    }),
    [
      user,
      bootstrapping,
      bootstrapAttempted,
      bootstrapSession,
      loginWithSession,
      refreshUser,
      logout,
      clearLocalSession,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider.');
  }
  return ctx;
}
