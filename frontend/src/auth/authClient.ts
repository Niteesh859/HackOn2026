/**
 * Auth adapter boundary — isolates sign-in/sign-up/session logic so Amazon Cognito
 * can be wired in later without touching UI components.
 *
 * MOCK: While Cognito IDs are not configured (VITE_COGNITO_USER_POOL_ID and
 * VITE_COGNITO_CLIENT_ID), sessions are persisted locally for development only.
 */

import type { AuthSession, SignInInput, SignUpInput } from '../types/auth';

const SESSION_STORAGE_KEY = 'andaaz_se_mock_session';
const SESSION_DURATION_MS = 1000 * 60 * 60 * 8; // 8 hours

export function isMockAuthEnabled(): boolean {
  const poolId = (import.meta.env.VITE_COGNITO_USER_POOL_ID ?? '').trim();
  const clientId = (import.meta.env.VITE_COGNITO_CLIENT_ID ?? '').trim();
  return !poolId || !clientId;
}

function assertMockOrThrow(): void {
  if (!isMockAuthEnabled()) {
    throw new Error(
      'Amazon Cognito is configured via env vars, but the Cognito SDK adapter has not been connected yet.',
    );
  }
}

function deriveDisplayName(email: string): string {
  const prefix = email.split('@')[0] ?? 'Cook';
  return prefix
    .split(/[._-]+/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

function readStoredSession(): AuthSession | null {
  try {
    const raw = window.localStorage.getItem(SESSION_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as AuthSession;
    if (!parsed?.accessToken || !parsed?.user?.id || !parsed.expiresAt) {
      window.localStorage.removeItem(SESSION_STORAGE_KEY);
      return null;
    }
    if (parsed.expiresAt <= Date.now()) {
      window.localStorage.removeItem(SESSION_STORAGE_KEY);
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

function writeStoredSession(session: AuthSession): void {
  try {
    window.localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(session));
  } catch {
    // Ignore storage quota or privacy-mode errors
  }
}

function clearStoredSession(): void {
  try {
    window.localStorage.removeItem(SESSION_STORAGE_KEY);
  } catch {
    // Ignore storage errors
  }
}

function createMockSession(id: string, name: string, email: string): AuthSession {
  return {
    user: { id, name, email },
    // MOCK token — never accepted by a real backend
    accessToken: `mock-token-${id}`,
    expiresAt: Date.now() + SESSION_DURATION_MS,
  };
}

export async function restoreSession(): Promise<AuthSession | null> {
  if (!isMockAuthEnabled()) {
    return null;
  }
  // MOCK
  return readStoredSession();
}

export async function signInWithEmail(input: SignInInput): Promise<AuthSession> {
  assertMockOrThrow();
  const email = input.email.trim().toLowerCase();
  if (!email || !email.includes('@')) {
    throw new Error('Please enter a valid email address.');
  }
  if (input.password.length < 6) {
    throw new Error('Password must be at least 6 characters.');
  }

  // MOCK: Map the default demo email to "demo-user" so seeded recipes belong to them
  const isDemo = email === 'demo@andaazse.app';
  const userId = isDemo ? 'demo-user' : 'demo-user';
  const displayName = isDemo ? 'Demo Cook' : deriveDisplayName(email);
  const session = createMockSession(userId, displayName, email);
  writeStoredSession(session);
  return session;
}

export async function signUpWithEmail(input: SignUpInput): Promise<AuthSession> {
  assertMockOrThrow();
  const name = input.name.trim();
  const email = input.email.trim().toLowerCase();
  if (!name) {
    throw new Error('Please enter your name.');
  }
  if (!email || !email.includes('@')) {
    throw new Error('Please enter a valid email address.');
  }
  if (input.password.length < 6) {
    throw new Error('Password must be at least 6 characters.');
  }

  // MOCK
  const session = createMockSession('demo-user', name, email);
  writeStoredSession(session);
  return session;
}

export async function signOutCurrentUser(): Promise<void> {
  // MOCK
  clearStoredSession();
}
