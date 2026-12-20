/**
 * Authentication types for the three frontend modes:
 * - mock: local email/password sessions (no backend needed);
 * - demo: local demo accounts `demo-a` / `demo-b` against http://127.0.0.1:5000;
 * - cognito: Amazon Cognito user pool using the access token for API calls.
 */

export type AuthMode = 'mock' | 'demo' | 'cognito';

export interface AuthUser {
  id: string;
  /** Display name. Cognito accounts may not have a `name` attribute. */
  name: string;
  email?: string;
}

export interface AuthSession {
  mode: AuthMode;
  user: AuthUser;
  /** Bearer token sent to Flask. Never an ID token, never sent to S3. */
  accessToken: string;
  /** Cognito only. */
  idToken?: string;
  /** Cognito only; used to refresh the access token. */
  refreshToken?: string;
  /** Unix epoch milliseconds. */
  expiresAt: number;
}

export interface SignInInput {
  email: string;
  password: string;
}

export interface SignUpInput {
  name: string;
  email: string;
  password: string;
}

/** Returned when Cognito requires NEW_PASSWORD_REQUIRED (admin-created users). */
export interface NewPasswordChallenge {
  username: string;
  session: string;
  requiredAttributes: string[];
}

export interface DemoAccount {
  token: 'demo-a' | 'demo-b';
  name: string;
  description: string;
}
