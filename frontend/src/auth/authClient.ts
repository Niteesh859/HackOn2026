/**
 * Auth adapter for the three modes:
 *
 * - `mock`    — local email/password session (default with no env configured).
 * - `demo`    — flask demo accounts `demo-a` / `demo-b`; no password, no signup.
 * - `cognito` — Amazon Cognito user pool via the public REST API:
 *               USER_PASSWORD_AUTH, NEW_PASSWORD_REQUIRED challenge,
 *               REFRESH_TOKEN_AUTH, and the AccessToken sent to Flask.
 *
 * Cognito accounts use email verification or an invitation password.
 *
 * No secrets live here; pool/client IDs are public SPA configuration.
 */

import type {
  AuthMode,
  AuthSession,
  AuthUser,
  DemoAccount,
  NewPasswordChallenge,
  SignInInput,
  SignUpInput,
} from '../types/auth';

export class AuthError extends Error {
  readonly code?: string;

  constructor(message: string, code?: string) {
    super(message);
    this.name = 'AuthError';
    this.code = code;
  }
}

const STORAGE_KEYS: Record<AuthMode, string> = {
  mock: 'andaaz_se_mock_session',
  demo: 'andaaz_se_demo_session',
  cognito: 'andaaz_se_cognito_session',
};

const MOCK_SESSION_DURATION_MS = 1000 * 60 * 60 * 8;
const DEMO_SESSION_DURATION_MS = 1000 * 60 * 60 * 12;
const REFRESH_SKEW_MS = 60_000;

export const DEMO_ACCOUNTS: readonly DemoAccount[] = [
  { token: 'demo-a', name: 'Demo Cook A', description: 'Creates, uploads, answers and publishes recipes' },
  { token: 'demo-b', name: 'Demo Cook B', description: 'Second account for private/public access checks' },
];

export function getAuthMode(): AuthMode {
  if (import.meta.env.VITE_DEMO === 'true') return 'demo';
  if (import.meta.env.VITE_USE_MOCK === 'false') return 'cognito';
  return 'mock';
}

/** Demo accounts are fixed. Cognito registration requires email confirmation. */
export function isSelfSignUpEnabled(): boolean {
  return getAuthMode() !== 'demo';
}

export function isMockAuthEnabled(): boolean {
  return getAuthMode() === 'mock';
}

function readStoredSession(mode: AuthMode): AuthSession | null {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEYS[mode]);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as AuthSession;
    if (
      parsed?.mode !== mode ||
      !parsed.accessToken ||
      !parsed.user?.id ||
      typeof parsed.expiresAt !== 'number'
    ) {
      window.localStorage.removeItem(STORAGE_KEYS[mode]);
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

function writeStoredSession(session: AuthSession): void {
  try {
    window.localStorage.setItem(STORAGE_KEYS[session.mode], JSON.stringify(session));
  } catch {
    // Ignore storage quota or privacy-mode errors
  }
}

function clearStoredSession(mode: AuthMode): void {
  try {
    window.localStorage.removeItem(STORAGE_KEYS[mode]);
  } catch {
    // Ignore storage errors
  }
}

function deriveDisplayName(email: string): string {
  const prefix = email.split('@')[0] ?? 'Cook';
  const words = prefix
    .split(/[._-]+/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1));
  return words.join(' ') || 'Cook';
}

export async function restoreSession(): Promise<AuthSession | null> {
  const mode = getAuthMode();
  const stored = readStoredSession(mode);
  if (!stored) return null;

  if (mode === 'cognito') {
    try {
      return await ensureFreshSession(stored);
    } catch {
      clearStoredSession(mode);
      return null;
    }
  }

  if (stored.expiresAt <= Date.now()) {
    clearStoredSession(mode);
    return null;
  }
  return stored;
}

// ─────────────────────────────────────────────────────────────────────────────
// Mock and demo modes
// ─────────────────────────────────────────────────────────────────────────────

function createMockSession(id: string, name: string, email: string): AuthSession {
  return {
    mode: 'mock',
    user: { id, name, email },
    accessToken: `mock-token-${id}`,
    expiresAt: Date.now() + MOCK_SESSION_DURATION_MS,
  };
}

export async function signInWithEmail(input: SignInInput): Promise<AuthSession> {
  if (getAuthMode() !== 'mock') {
    throw new AuthError('Email sign-in is not available in this mode.');
  }
  const email = input.email.trim().toLowerCase();
  if (!email || !email.includes('@')) {
    throw new AuthError('Please enter a valid email address.');
  }
  if (input.password.length < 6) {
    throw new AuthError('Password must be at least 6 characters.');
  }

  // MOCK: mock recipes are owned by demo-user so seeded entries belong to the signer.
  const isDemo = email === 'demo@andaazse.app';
  const displayName = isDemo ? 'Demo Cook' : deriveDisplayName(email);
  const session = createMockSession('demo-user', displayName, email);
  writeStoredSession(session);
  return session;
}

export async function signUpWithEmail(input: SignUpInput): Promise<AuthSession> {
  if (getAuthMode() !== 'mock') {
    throw new AuthError('Self sign-up is disabled. Accounts are created by the project owner.');
  }
  const name = input.name.trim();
  const email = input.email.trim().toLowerCase();
  if (!name) throw new AuthError('Please enter your name.');
  if (!email || !email.includes('@')) throw new AuthError('Please enter a valid email address.');
  if (input.password.length < 6) throw new AuthError('Password must be at least 6 characters.');
  const session = createMockSession('demo-user', name, email);
  writeStoredSession(session);
  return session;
}

export async function signInWithDemoAccount(token: 'demo-a' | 'demo-b'): Promise<AuthSession> {
  if (getAuthMode() !== 'demo') {
    throw new AuthError('Demo accounts are only available with VITE_DEMO=true.');
  }
  const account = DEMO_ACCOUNTS.find((item) => item.token === token);
  if (!account) throw new AuthError('Unknown demo account.');
  const session: AuthSession = {
    mode: 'demo',
    user: { id: account.token, name: account.name },
    accessToken: account.token,
    expiresAt: Date.now() + DEMO_SESSION_DURATION_MS,
  };
  writeStoredSession(session);
  return session;
}

// ─────────────────────────────────────────────────────────────────────────────
// Amazon Cognito mode (REST API, no SDK dependency)
// ─────────────────────────────────────────────────────────────────────────────

interface CognitoConfig {
  region: string;
  clientId: string;
}

interface CognitoAuthResult {
  AccessToken?: string;
  IdToken?: string;
  RefreshToken?: string;
  ExpiresIn?: number;
}

interface CognitoResponse {
  UserConfirmed?: boolean;
  AuthenticationResult?: CognitoAuthResult;
  ChallengeName?: string;
  Session?: string;
  ChallengeParameters?: Record<string, string>;
}

function getCognitoConfig(): CognitoConfig | null {
  const clientId = (import.meta.env.VITE_COGNITO_CLIENT_ID ?? '').trim();
  if (!clientId) return null;
  return {
    region: (import.meta.env.VITE_COGNITO_REGION ?? '').trim() || 'ap-south-1',
    clientId,
  };
}

function cognitoErrorMessage(type: string | undefined, message: string | undefined, fallback: string): string {
  const short = type?.split('#').pop() ?? '';
  switch (short) {
    case 'UsernameExistsException':
      return 'Try signing in, verifying your email or resetting your password.';
    case 'CodeMismatchException':
      return 'That code is incorrect. Try the latest code in your email.';
    case 'ExpiredCodeException':
      return 'That code has expired. Request a new code.';
    case 'CodeDeliveryFailureException':
      return 'We could not send the email. Check the address and try again later.';
    case 'NotAuthorizedException':
    case 'UserNotFoundException':
      return 'Incorrect email or password.';
    case 'UserNotConfirmedException':
      return 'This account is not confirmed yet.';
    case 'PasswordResetRequiredException':
      return 'You must reset your password before signing in.';
    case 'TooManyRequestsException':
    case 'LimitExceededException':
      return 'Too many attempts. Please wait a moment and try again.';
    case 'InvalidPasswordException':
      return message || 'Please choose a stronger password.';
    case 'InvalidParameterException':
      return message || 'The sign-in request was rejected. Check the Cognito client settings.';
    default:
      return message || fallback;
  }
}

async function cognitoCall(
  target: 'InitiateAuth' | 'RespondToAuthChallenge' | AccountAction,
  body: Record<string, unknown>,
): Promise<CognitoResponse> {
  const config = getCognitoConfig();
  if (!config) {
    throw new AuthError('Cognito is not configured (VITE_COGNITO_CLIENT_ID is missing).');
  }
  let response: Response;
  try {
    response = await fetch(`https://cognito-idp.${config.region}.amazonaws.com/`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/x-amz-json-1.1',
        'X-Amz-Target': `AWSCognitoIdentityProviderService.${target}`,
      },
      body: JSON.stringify(body),
      credentials: 'omit',
    });
  } catch {
    throw new AuthError('Network error while contacting sign-in. Check your connection.');
  }

  const payload = (await response.json().catch(() => ({}))) as Record<string, unknown>;
  if (!response.ok) {
    const type = typeof payload.__type === 'string' ? payload.__type : undefined;
    const message = typeof payload.message === 'string' ? payload.message : undefined;
    throw new AuthError(cognitoErrorMessage(type, message, 'Request failed. Please try again.'), type?.split('#').pop());
  }
  return payload as CognitoResponse;
}

function decodeJwtPayload(token: string | undefined): Record<string, unknown> {
  if (!token) return {};
  try {
    const part = token.split('.')[1];
    if (!part) return {};
    const base64 = part.replace(/-/g, '+').replace(/_/g, '/');
    const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), '=');
    const bytes = Uint8Array.from(atob(padded), (char) => char.charCodeAt(0));
    return JSON.parse(new TextDecoder().decode(bytes)) as Record<string, unknown>;
  } catch {
    return {};
  }
}

function userFromClaims(
  claims: Record<string, unknown>,
  fallback?: { email?: string; username?: string },
): AuthUser {
  const email = typeof claims.email === 'string' ? claims.email : fallback?.email;
  const username =
    typeof claims['cognito:username'] === 'string'
      ? claims['cognito:username']
      : fallback?.username ?? email ?? 'cook';
  const id = typeof claims.sub === 'string' ? claims.sub : username;
  const name =
    typeof claims.name === 'string' && claims.name.trim()
      ? claims.name
      : typeof claims.given_name === 'string' && claims.given_name.trim()
        ? claims.given_name
        : deriveDisplayName(email ?? username);
  return { id, name, email };
}

function sessionFromAuthResult(
  result: CognitoAuthResult | undefined,
  previous?: AuthSession,
  hints?: { email?: string; username?: string },
): AuthSession {
  if (!result?.AccessToken) {
    throw new AuthError('Sign-in did not return an access token.');
  }
  const idClaims = decodeJwtPayload(result.IdToken);
  const accessClaims = decodeJwtPayload(result.AccessToken);
  const claims = Object.keys(idClaims).length ? idClaims : accessClaims;
  const user =
    Object.keys(claims).length > 0
      ? userFromClaims(claims, hints)
      : previous?.user ?? userFromClaims({}, hints);
  const expiresIn = typeof result.ExpiresIn === 'number' ? result.ExpiresIn : 3600;
  return {
    mode: 'cognito',
    user,
    accessToken: result.AccessToken,
    idToken: result.IdToken ?? previous?.idToken,
    refreshToken: result.RefreshToken ?? previous?.refreshToken,
    expiresAt: Date.now() + expiresIn * 1000,
  };
}

export type CognitoSignInOutcome =
  | { kind: 'session'; session: AuthSession }
  | { kind: 'new_password'; challenge: NewPasswordChallenge };

function parseRequiredAttributes(params: Record<string, string> | undefined): string[] {
  const raw = params?.requiredAttributes;
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw) as unknown;
    return Array.isArray(parsed) ? parsed.filter((v): v is string => typeof v === 'string') : [];
  } catch {
    return [];
  }
}

export async function signInWithCognito(input: SignInInput): Promise<CognitoSignInOutcome> {
  const config = getCognitoConfig();
  if (!config) {
    throw new AuthError('Cognito is not configured.');
  }
  const email = input.email.trim().toLowerCase();
  if (!email || !email.includes('@')) {
    throw new AuthError('Please enter a valid email address.');
  }
  if (!input.password) {
    throw new AuthError('Please enter your password.');
  }

  const result = await cognitoCall('InitiateAuth', {
    AuthFlow: 'USER_PASSWORD_AUTH',
    ClientId: config.clientId,
    AuthParameters: { USERNAME: email, PASSWORD: input.password },
  });

  if (result.ChallengeName === 'NEW_PASSWORD_REQUIRED') {
    return {
      kind: 'new_password',
      challenge: {
        username: email,
        session: result.Session ?? '',
        requiredAttributes: parseRequiredAttributes(result.ChallengeParameters),
      },
    };
  }
  if (result.ChallengeName) {
    throw new AuthError(`Unsupported sign-in challenge: ${result.ChallengeName}.`, result.ChallengeName);
  }

  const session = sessionFromAuthResult(result.AuthenticationResult, undefined, {
    email,
    username: email,
  });
  writeStoredSession(session);
  return { kind: 'session', session };
}

export async function completeNewPasswordChallenge(
  challenge: NewPasswordChallenge,
  newPassword: string,
): Promise<AuthSession> {
  const config = getCognitoConfig();
  if (!config) throw new AuthError('Cognito is not configured.');
  if (newPassword.length < 8) {
    throw new AuthError('New password must be at least 8 characters.');
  }
  const result = await cognitoCall('RespondToAuthChallenge', {
    ChallengeName: 'NEW_PASSWORD_REQUIRED',
    ClientId: config.clientId,
    Session: challenge.session,
    ChallengeResponses: {
      USERNAME: challenge.username,
      NEW_PASSWORD: newPassword,
    },
  });
  if (result.ChallengeName) {
    throw new AuthError(`Additional challenge required: ${result.ChallengeName}.`, result.ChallengeName);
  }
  const session = sessionFromAuthResult(result.AuthenticationResult, undefined, {
    email: challenge.username,
    username: challenge.username,
  });
  writeStoredSession(session);
  return session;
}

export async function refreshSession(session: AuthSession): Promise<AuthSession> {
  if (session.mode !== 'cognito') return session;
  const config = getCognitoConfig();
  if (!config) throw new AuthError('Cognito is not configured.');
  if (!session.refreshToken) throw new AuthError('No refresh token is available.');

  const result = await cognitoCall('InitiateAuth', {
    AuthFlow: 'REFRESH_TOKEN_AUTH',
    ClientId: config.clientId,
    AuthParameters: { REFRESH_TOKEN: session.refreshToken },
  });
  const next = sessionFromAuthResult(result.AuthenticationResult, session);
  writeStoredSession(next);
  return next;
}

/**
 * Returns a session whose access token is valid for at least another minute,
 * refreshing through Cognito when needed. Returns null when a local session
 * has expired.
 */
export async function ensureFreshSession(session: AuthSession): Promise<AuthSession | null> {
  if (session.expiresAt - Date.now() > REFRESH_SKEW_MS) return session;
  if (session.mode === 'cognito' && session.refreshToken) {
    return refreshSession(session);
  }
  if (session.expiresAt <= Date.now()) return null;
  return session;
}

export async function signOutCurrentUser(): Promise<void> {
  clearStoredSession('mock');
  clearStoredSession('demo');
  clearStoredSession('cognito');
}


type AccountRequest =
  | { action: 'SignUp'; password: string }
  | { action: 'ConfirmSignUp'; code: string }
  | { action: 'ResendConfirmationCode' | 'ForgotPassword' }
  | { action: 'ConfirmForgotPassword'; code: string; password: string };
type AccountAction = AccountRequest['action'];

export async function requestAccount(email: string, request: AccountRequest) {
  const config = getCognitoConfig();
  if (!config || getAuthMode() !== 'cognito') throw new AuthError('Cognito is not configured.');
  return cognitoCall(request.action, {
    ClientId: config.clientId,
    Username: email.trim().toLowerCase(),
    ...(request.action === 'SignUp' ? { UserAttributes: [{ Name: 'email', Value: email.trim().toLowerCase() }] } : {}),
    ...('password' in request ? { Password: request.password } : {}),
    ...('code' in request ? { ConfirmationCode: request.code.trim() } : {}),
  });
}
