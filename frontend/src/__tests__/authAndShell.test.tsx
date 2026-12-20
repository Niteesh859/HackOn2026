import { useState } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { AppRoutes } from '../App';
import { AuthProvider, useAuth } from '../auth/AuthContext';
import { LoginPage } from '../auth/LoginPage';
import { listMyRecipes } from '../api/client';
import { resetMockStore } from '../api/mockAdapter';

function renderAppAt(path: string) {
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </AuthProvider>,
  );
}

function makeJwt(payload: Record<string, unknown>): string {
  const encode = (value: unknown) =>
    btoa(JSON.stringify(value)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  return `${encode({ alg: 'none', typ: 'JWT' })}.${encode(payload)}.sig`;
}

const cognitoAccessToken = makeJwt({
  sub: 'sub-cook-1',
  email: 'cook@example.com',
  name: 'Asha Rao',
});
const cognitoIdToken = makeJwt({
  sub: 'sub-cook-1',
  email: 'cook@example.com',
  name: 'Asha Rao',
});

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function stubMockEnv() {
  vi.stubEnv('VITE_DEMO', '');
  vi.stubEnv('VITE_USE_MOCK', '');
  vi.stubEnv('VITE_API_BASE_URL', '');
  vi.stubEnv('VITE_COGNITO_CLIENT_ID', '');
  vi.stubEnv('VITE_COGNITO_REGION', '');
}

function stubDemoEnv() {
  vi.stubEnv('VITE_DEMO', 'true');
  vi.stubEnv('VITE_USE_MOCK', '');
  vi.stubEnv('VITE_API_BASE_URL', '');
}

function stubCognitoEnv() {
  vi.stubEnv('VITE_DEMO', '');
  vi.stubEnv('VITE_USE_MOCK', 'false');
  vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.com');
  vi.stubEnv('VITE_COGNITO_CLIENT_ID', 'public-client-id');
  vi.stubEnv('VITE_COGNITO_REGION', 'ap-south-1');
  vi.stubEnv('VITE_COGNITO_USER_POOL_ID', 'ap-south-1_example');
}

describe('Mock-mode auth and AppShell', () => {
  beforeEach(() => {
    resetMockStore();
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
    window.localStorage.clear();
    stubMockEnv();
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it('redirects signed-out users to the login screen', async () => {
    renderAppAt('/my-recipes');
    expect(await screen.findByRole('heading', { name: 'Andaaz Se' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Create an account' })).toBeInTheDocument();
  });

  it('signs in, renders the AppShell with three tabs and mock banner, and signs out', async () => {
    const user = userEvent.setup();
    renderAppAt('/my-recipes');

    await screen.findByRole('button', { name: 'Sign in' });
    await user.type(screen.getByLabelText('Password'), 'secret123');
    await user.type(screen.getByLabelText(/email address/i), 'demo@andaazse.app');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(await screen.findByRole('link', { name: 'My recipes' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Other recipes' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Upload' })).toBeInTheDocument();
    expect(screen.getByText('Demo Cook')).toBeInTheDocument();
    expect(screen.getByText(/Mock data mode/i)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Skip to main content' })).toHaveAttribute(
      'href',
      '#main-content',
    );
    expect(screen.getByRole('main')).toHaveAttribute('id', 'main-content');
    expect(await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Sign out' }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument();
    });
    expect(window.localStorage.getItem('andaaz_se_mock_session')).toBeNull();
  });

  it('creates a local mock account through the sign-up tab', async () => {
    const user = userEvent.setup();
    renderAppAt('/my-recipes');

    await user.click(await screen.findByRole('button', { name: 'Create an account' }));
    await user.type(screen.getByLabelText('Full name'), 'Priya Sharma');
    await user.type(screen.getByLabelText('Email address'), 'priya@example.com');
    await user.type(screen.getByLabelText('Password'), 'secret123');
    await user.click(screen.getByRole('button', { name: 'Create account' }));

    expect(await screen.findByText('Priya Sharma')).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'My recipes' })).toBeInTheDocument();
  });
});

describe('Demo-mode auth', () => {
  beforeEach(() => {
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
    window.localStorage.clear();
    stubDemoEnv();
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it('offers demo-a/demo-b buttons without a password or sign-up and calls the local demo API', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({ data: [] }));
    const user = userEvent.setup();
    renderAppAt('/my-recipes');

    const demoButtons = await screen.findAllByRole('button', { name: /Continue as Demo Cook/ });
    expect(demoButtons).toHaveLength(2);
    expect(screen.queryByLabelText('Password')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Create an account' })).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Continue as Demo Cook B' }));

    expect(await screen.findByText('Demo Cook B')).toBeInTheDocument();
    expect(screen.getByText(/Demo mode — local Flask demo backend/i)).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'No recipes yet' })).toBeInTheDocument();

    const stored = JSON.parse(window.localStorage.getItem('andaaz_se_demo_session') ?? '{}');
    expect(stored).toMatchObject({ mode: 'demo', accessToken: 'demo-b' });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('http://127.0.0.1:5000/recipes');
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer demo-b');
  });
});

describe('Cognito-mode auth', () => {
  beforeEach(() => {
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
    window.localStorage.clear();
    stubCognitoEnv();
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it('registers with Cognito, handles a wrong code, resends and confirms before sign-in', async () => {
    const api = vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({ UserConfirmed: false }))
      .mockResolvedValueOnce(jsonResponse({ __type: 'CodeMismatchException' }, 400))
      .mockResolvedValueOnce(jsonResponse({}))
      .mockResolvedValueOnce(jsonResponse({}));
    const user = userEvent.setup();
    renderAppAt('/login');
    await user.click(await screen.findByRole('button', { name: 'Create an account' }));
    await user.type(screen.getByLabelText('Email address'), 'Cook@example.com');
    await user.type(screen.getByLabelText('Password'), 'Test-pass9');
    await user.click(screen.getByRole('button', { name: 'Create account' }));
    await user.type(await screen.findByLabelText('Email code'), '111111');
    await user.click(screen.getByRole('button', { name: 'Verify email' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('incorrect');
    await user.click(screen.getByRole('button', { name: 'Resend code' }));
    await user.type(screen.getByLabelText('Email code'), '012345');
    await user.click(screen.getByRole('button', { name: 'Verify email' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Email verified');
    expect(screen.getByLabelText('Password')).toHaveValue('');
    expect(api.mock.calls.map(([, init]) => new Headers(init?.headers).get('X-Amz-Target')?.split('.').pop()))
      .toEqual(['SignUp', 'ConfirmSignUp', 'ResendConfirmationCode', 'ConfirmSignUp']);
    expect(JSON.parse(String(api.mock.calls[0][1]?.body))).toEqual({
      ClientId: 'public-client-id', Username: 'cook@example.com', Password: 'Test-pass9',
      UserAttributes: [{ Name: 'email', Value: 'cook@example.com' }],
    });
    expect(JSON.parse(String(api.mock.calls[3][1]?.body))).toEqual({
      ClientId: 'public-client-id', Username: 'cook@example.com', ConfirmationCode: '012345',
    });
    expect(localStorage.getItem('andaaz_se_cognito_session')).toBeNull();
  });

  it('recovers an unconfirmed account without creating it again', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse({ __type: 'UserNotConfirmedException' }, 400));
    const user = userEvent.setup();
    renderAppAt('/login');
    await user.type(await screen.findByLabelText('Email address'), 'cook@example.com');
    await user.type(screen.getByLabelText('Password'), 'Test-pass9');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByLabelText('Email code')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Resend code' })).toBeInTheDocument();
  });

  it('resets the password with an email code and returns to sign-in', async () => {
    const api = vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({})).mockResolvedValueOnce(jsonResponse({}));
    const user = userEvent.setup();
    renderAppAt('/login');
    await user.click(await screen.findByRole('button', { name: 'Forgot password?' }));
    await user.type(screen.getByLabelText('Email address'), 'cook@example.com');
    await user.click(screen.getByRole('button', { name: 'Send reset code' }));
    await user.type(await screen.findByLabelText('Email code'), '012345');
    await user.type(screen.getByLabelText('New password'), 'Changed-pass9');
    await user.click(screen.getByRole('button', { name: 'Reset password' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Password updated');
    expect(new Headers(api.mock.calls[1][1]?.headers).get('X-Amz-Target')).toContain('ConfirmForgotPassword');
    expect(JSON.parse(String(api.mock.calls[1][1]?.body))).toMatchObject({ ConfirmationCode: '012345', Password: 'Changed-pass9' });
  });

  it('offers self sign-up alongside password sign-in and completes NEW_PASSWORD_REQUIRED', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        jsonResponse({
          ChallengeName: 'NEW_PASSWORD_REQUIRED',
          Session: 'cognito-session-1',
          ChallengeParameters: { requiredAttributes: '["user.email"]' },
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          AuthenticationResult: {
            AccessToken: cognitoAccessToken,
            IdToken: cognitoIdToken,
            RefreshToken: 'refresh-token-1',
            ExpiresIn: 3600,
          },
        }),
      );

    const user = userEvent.setup();
    render(
      <AuthProvider>
        <MemoryRouter initialEntries={['/login']}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/my-recipes" element={<div>My Recipes Destination</div>} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>,
    );

    await screen.findByRole('button', { name: 'Sign in' });
    expect(screen.getByRole('button', { name: 'Create an account' })).toBeInTheDocument();

    await user.type(screen.getByLabelText('Email address'), 'cook@example.com');
    await user.type(screen.getByLabelText('Password'), 'temp-password');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));

    // Challenge screen asks for a new password; mismatch is blocked client-side.
    await screen.findByRole('button', { name: 'Set new password' });
    await user.type(screen.getByLabelText('New password'), 'newpassword1');
    await user.type(screen.getByLabelText('Confirm new password'), 'different1');
    await user.click(screen.getByRole('button', { name: 'Set new password' }));
    expect(await screen.findByText('The two passwords do not match.')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);

    await user.clear(screen.getByLabelText('Confirm new password'));
    await user.type(screen.getByLabelText('Confirm new password'), 'newpassword1');
    await user.click(screen.getByRole('button', { name: 'Set new password' }));

    expect(await screen.findByText('My Recipes Destination')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);

    const [initiateUrl, initiateInit] = fetchMock.mock.calls[0];
    expect(initiateUrl).toBe('https://cognito-idp.ap-south-1.amazonaws.com/');
    expect(new Headers(initiateInit?.headers).get('X-Amz-Target')).toBe(
      'AWSCognitoIdentityProviderService.InitiateAuth',
    );
    expect(JSON.parse(String(initiateInit?.body))).toEqual({
      AuthFlow: 'USER_PASSWORD_AUTH',
      ClientId: 'public-client-id',
      AuthParameters: { USERNAME: 'cook@example.com', PASSWORD: 'temp-password' },
    });

    const [, respondInit] = fetchMock.mock.calls[1];
    expect(new Headers(respondInit?.headers).get('X-Amz-Target')).toBe(
      'AWSCognitoIdentityProviderService.RespondToAuthChallenge',
    );
    expect(JSON.parse(String(respondInit?.body))).toEqual({
      ChallengeName: 'NEW_PASSWORD_REQUIRED',
      ClientId: 'public-client-id',
      Session: 'cognito-session-1',
      ChallengeResponses: { USERNAME: 'cook@example.com', NEW_PASSWORD: 'newpassword1' },
    });

    const stored = JSON.parse(window.localStorage.getItem('andaaz_se_cognito_session') ?? '{}');
    expect(stored).toMatchObject({
      mode: 'cognito',
      accessToken: cognitoAccessToken,
      refreshToken: 'refresh-token-1',
    });
    expect(stored.expiresAt).toBeGreaterThan(Date.now());
  });

  it('surfaces a friendly Cognito error for wrong credentials', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({ __type: 'NotAuthorizedException', message: 'Incorrect username or password.' }, 400),
    );
    const user = userEvent.setup();
    render(
      <AuthProvider>
        <MemoryRouter initialEntries={['/login']}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>,
    );

    await screen.findByRole('button', { name: 'Sign in' });
    await user.type(screen.getByLabelText('Email address'), 'cook@example.com');
    await user.type(screen.getByLabelText('Password'), 'wrong-password');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Incorrect email or password.');
  });

  it('refreshes the Cognito access token on a 401 and retries the API call once', async () => {
    const initialSession = {
      mode: 'cognito',
      user: { id: 'sub-cook-1', name: 'Asha Rao', email: 'cook@example.com' },
      accessToken: cognitoAccessToken,
      idToken: cognitoIdToken,
      refreshToken: 'refresh-token-1',
      expiresAt: Date.now() + 60 * 60 * 1000,
    };
    window.localStorage.setItem('andaaz_se_cognito_session', JSON.stringify(initialSession));

    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      // 1. First API call is rejected with 401 INVALID_TOKEN.
      .mockResolvedValueOnce(jsonResponse({ error: { code: 'INVALID_TOKEN' } }, 401))
      // 2. AuthContext refreshes with REFRESH_TOKEN_AUTH.
      .mockResolvedValueOnce(
        jsonResponse({
          AuthenticationResult: { AccessToken: 'refreshed-access-token', ExpiresIn: 3600 },
        }),
      )
      // 3. The client retries the API call with the refreshed token.
      .mockResolvedValueOnce(
        jsonResponse({
          data: [
            {
              recipeId: 'rec-1',
              title: 'Refreshed Recipe',
              status: 'READY',
              visibility: 'private',
              version: 2,
              createdAt: '2026-12-20T08:00:00Z',
              isOwner: true,
              openQuestionCount: 0,
            },
          ],
        }),
      );

    const trigger = { current: null as null | (() => void) };

    function Probe() {
      const auth = useAuth();
      const [titles, setTitles] = useState<string[]>([]);
      const [callError, setCallError] = useState('');
      trigger.current = () => {
        void listMyRecipes()
          .then((recipes) => setTitles(recipes.map((recipe) => recipe.title)))
          .catch((error: unknown) => setCallError(error instanceof Error ? error.message : 'failed'));
      };
      return (
        <div>
          <span data-testid="probe-user">{auth.user?.name ?? 'none'}</span>
          <span data-testid="probe-titles">{titles.join(',')}</span>
          <span data-testid="probe-error">{callError}</span>
        </div>
      );
    }

    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );

    await waitFor(() =>
      expect(screen.getByTestId('probe-user')).toHaveTextContent('Asha Rao'),
    );
    trigger.current?.();

    await waitFor(() =>
      expect(screen.getByTestId('probe-titles')).toHaveTextContent('Refreshed Recipe'),
    );
    expect(screen.getByTestId('probe-error')).toHaveTextContent('');
    expect(fetchMock).toHaveBeenCalledTimes(3);

    const [, refreshInit] = fetchMock.mock.calls[1];
    expect(new Headers(refreshInit?.headers).get('X-Amz-Target')).toBe(
      'AWSCognitoIdentityProviderService.InitiateAuth',
    );
    expect(JSON.parse(String(refreshInit?.body))).toEqual({
      AuthFlow: 'REFRESH_TOKEN_AUTH',
      ClientId: 'public-client-id',
      AuthParameters: { REFRESH_TOKEN: 'refresh-token-1' },
    });

    const [retryUrl, retryInit] = fetchMock.mock.calls[2];
    expect(retryUrl).toBe('https://api.example.com/recipes');
    expect(new Headers(retryInit?.headers).get('Authorization')).toBe(
      'Bearer refreshed-access-token',
    );

    const stored = JSON.parse(window.localStorage.getItem('andaaz_se_cognito_session') ?? '{}');
    expect(stored.accessToken).toBe('refreshed-access-token');
    expect(stored.refreshToken).toBe('refresh-token-1');
  });
});
