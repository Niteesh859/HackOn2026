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
import type {
  AuthMode,
  AuthSession,
  AuthUser,
  NewPasswordChallenge,
  SignInInput,
  SignUpInput,
} from '../types/auth';
import {
  completeNewPasswordChallenge,
  ensureFreshSession,
  getAuthMode,
  isSelfSignUpEnabled as isSelfSignUpMode,
  refreshSession,
  restoreSession,
  signInWithCognito,
  signInWithDemoAccount,
  signInWithEmail,
  signOutCurrentUser,
  signUpWithEmail,
} from './authClient';

interface AuthContextValue {
  mode: AuthMode;
  user: AuthUser | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  error: string | null;
  /** Present when Cognito requires the user to choose a new password. */
  pendingChallenge: NewPasswordChallenge | null;
  isSelfSignUpEnabled: boolean;
  signIn: (input: SignInInput) => Promise<void>;
  signInDemo: (token: 'demo-a' | 'demo-b') => Promise<void>;
  signUp: (input: SignUpInput) => Promise<void>;
  completeNewPassword: (newPassword: string) => Promise<void>;
  cancelChallenge: () => void;
  signOut: () => Promise<void>;
  clearError: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof Error ? err.message : fallback;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSessionState] = useState<AuthSession | null>(null);
  const [pendingChallenge, setPendingChallenge] = useState<NewPasswordChallenge | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const mode = getAuthMode();
  const sessionRef = useRef<AuthSession | null>(null);

  const setActiveSession = useCallback((next: AuthSession | null) => {
    sessionRef.current = next;
    setSessionState(next);
  }, []);

  // Wire auth state into the central API client once on mount.
  useEffect(() => {
    setAccessTokenProvider(async () => {
      const current = sessionRef.current;
      if (!current) return null;
      try {
        const fresh = await ensureFreshSession(current);
        if (!fresh) return null;
        if (fresh !== current) {
          setActiveSession(fresh);
        }
        return fresh.accessToken;
      } catch {
        return null;
      }
    });

    setUserContextProvider(() => {
      const current = sessionRef.current;
      if (!current) return null;
      return { id: current.user.id, name: current.user.name };
    });

    // On 401: refresh and retry once when possible; otherwise sign out.
    setUnauthorizedHandler(async () => {
      const current = sessionRef.current;
      if (!current) return false;
      if (current.mode === 'cognito' && current.refreshToken) {
        try {
          const fresh = await refreshSession(current);
          setActiveSession(fresh);
          return true;
        } catch {
          // Refresh failed — fall through and sign out.
        }
      }
      await signOutCurrentUser();
      setActiveSession(null);
      setError('Your session expired. Please sign in again.');
      return false;
    });

    return () => {
      setUnauthorizedHandler(null);
    };
  }, [setActiveSession]);

  // Restore persisted session on app start (refreshing Cognito tokens if needed).
  useEffect(() => {
    let active = true;
    restoreSession()
      .then((restored) => {
        if (active) {
          setActiveSession(restored);
        }
      })
      .catch(() => {
        if (active) setActiveSession(null);
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [setActiveSession]);

  const signIn = useCallback(
    async (input: SignInInput) => {
      setError(null);
      try {
        if (mode === 'cognito') {
          const outcome = await signInWithCognito(input);
          if (outcome.kind === 'new_password') {
            setPendingChallenge(outcome.challenge);
            return;
          }
          setPendingChallenge(null);
          setActiveSession(outcome.session);
          return;
        }
        if (mode === 'demo') {
          throw new Error('Choose a demo account to continue.');
        }
        const next = await signInWithEmail(input);
        setActiveSession(next);
      } catch (err) {
        const message = errorMessage(err, 'Unable to sign in.');
        setError(message);
        throw err;
      }
    },
    [mode, setActiveSession],
  );

  const signInDemo = useCallback(
    async (token: 'demo-a' | 'demo-b') => {
      setError(null);
      try {
        const next = await signInWithDemoAccount(token);
        setActiveSession(next);
      } catch (err) {
        const message = errorMessage(err, 'Unable to start the demo session.');
        setError(message);
        throw err;
      }
    },
    [setActiveSession],
  );

  const signUp = useCallback(
    async (input: SignUpInput) => {
      setError(null);
      try {
        if (!isSelfSignUpMode()) {
          throw new Error('Self sign-up is disabled. Accounts are created by the project owner.');
        }
        const next = await signUpWithEmail(input);
        setActiveSession(next);
      } catch (err) {
        const message = errorMessage(err, 'Unable to create account.');
        setError(message);
        throw err;
      }
    },
    [setActiveSession],
  );

  const completeNewPassword = useCallback(
    async (newPassword: string) => {
      if (!pendingChallenge) return;
      setError(null);
      try {
        const next = await completeNewPasswordChallenge(pendingChallenge, newPassword);
        setPendingChallenge(null);
        setActiveSession(next);
      } catch (err) {
        const message = errorMessage(err, 'Unable to set the new password.');
        setError(message);
        throw err;
      }
    },
    [pendingChallenge, setActiveSession],
  );

  const cancelChallenge = useCallback(() => {
    setPendingChallenge(null);
    setError(null);
  }, []);

  const handleSignOut = useCallback(async () => {
    await signOutCurrentUser();
    setActiveSession(null);
    setPendingChallenge(null);
    setError(null);
  }, [setActiveSession]);

  const clearError = useCallback(() => setError(null), []);

  const value = useMemo<AuthContextValue>(
    () => ({
      mode,
      user: session?.user ?? null,
      isAuthenticated: Boolean(session?.user),
      isLoading,
      error,
      pendingChallenge,
      isSelfSignUpEnabled: isSelfSignUpMode(),
      signIn,
      signInDemo,
      signUp,
      completeNewPassword,
      cancelChallenge,
      signOut: handleSignOut,
      clearError,
    }),
    [
      mode,
      session,
      isLoading,
      error,
      pendingChallenge,
      signIn,
      signInDemo,
      signUp,
      completeNewPassword,
      cancelChallenge,
      handleSignOut,
      clearError,
    ],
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
