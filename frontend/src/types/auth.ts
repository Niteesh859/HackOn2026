/**
 * Authentication types shared across src/auth/ and src/api/client.ts.
 * Ready to map onto Amazon Cognito ID token claims once backend/infra outputs exist.
 */

export interface AuthUser {
  id: string;
  name: string;
  email: string;
}

export interface AuthSession {
  user: AuthUser;
  accessToken: string;
  expiresAt: number; // Unix epoch in milliseconds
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
