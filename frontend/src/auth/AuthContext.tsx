import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import {
  setAccessTokenProvider,
  setUnauthorizedHandler,
  setUserContextProvider,
} from '../api/client';
import type { AuthSession, AuthUser, SignInInput, SignUpInput } from '../types/auth';
import {
  restoreSession,
  signInWithEmail,
  signOutCurrentUser,
  signUpWithEmail,
} from './authClient';

interface AuthContextValue {
  user: AuthUser | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  error: string | null;
  signIn: (input: SignInInput) => Promise<void>;
  signUp: (input: SignUpInput) => Promise<void>;
  signOut: () => Promise<void>;
  clearError: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<AuthSession | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const sessionRef = useRef<AuthSession | null>(null);
  sessionRef.current = session;

  const handleSignOut = useCallback(async () => {
    await signOutCurrentUser();
    setSession(null);
    setError(null);
  }, []);

  // Wire auth state into the central API client once on mount
  useEffect(() => {
    setAccessTokenProvider(() => {
      const current = sessionRef.current;
      if (!current || current.expiresAt <= Date.now()) {
        return null;
      }
      return current.accessToken;
    });

    setUserContextProvider(() => {
      const current = sessionRef.current;
      if (!current) return null;
      return { id: current.user.id, name: current.user.name };
    });

    setUnauthorizedHandler(() => {
      void signOutCurrentUser();
      setSession(null);
      setError('Your session expired. Please sign in again.');
    });

    return () => {
      setUnauthorizedHandler(null);
    };
  }, []);

  // Restore persisted session on app start
  useEffect(() => {
    let active = true;
    restoreSession()
      .then((restored) => {
        if (active) {
          setSession(restored);
        }
      })
      .catch(() => {
        if (active) {
          setSession(null);
        }
      })
      .finally(() => {
        if (active) {
          setIsLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, []);

  const signIn = useCallback(async (input: SignInInput) => {
    setError(null);
    try {
      const next = await signInWithEmail(input);
      setSession(next);
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Unable to sign in.';
      setError(message);
      throw err;
    }
  }, []);

  const signUp = useCallback(async (input: SignUpInput) => {
    setError(null);
    try {
      const next = await signUpWithEmail(input);
      setSession(next);
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Unable to create account.';
      setError(message);
      throw err;
    }
  }, []);

  const clearError = useCallback(() => {
    setError(null);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user: session?.user ?? null,
      isAuthenticated: Boolean(session?.user),
      isLoading,
      error,
      signIn,
      signUp,
      signOut: handleSignOut,
      clearError,
    }),
    [session, isLoading, error, signIn, signUp, handleSignOut, clearError],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside an AuthProvider.');
  }
  return ctx;
}
