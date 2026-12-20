import { useState, type FormEvent } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { BrandIcon } from '../components/Icons';
import { DEMO_ACCOUNTS } from './authClient';
import { useAuth } from './AuthContext';

type AuthModeTab = 'signin' | 'signup';

interface RedirectState {
  from?: { pathname?: string };
}

export function LoginPage() {
  const {
    mode,
    isAuthenticated,
    isLoading,
    signIn,
    signInDemo,
    signUp,
    error,
    clearError,
    pendingChallenge,
    completeNewPassword,
    cancelChallenge,
    isSelfSignUpEnabled,
  } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [tab, setTab] = useState<AuthModeTab>('signin');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [localError, setLocalError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const redirectTo = (location.state as RedirectState | null)?.from?.pathname || '/my-recipes';

  if (!isLoading && isAuthenticated) {
    return <Navigate to={redirectTo} replace />;
  }

  const handleModeSwitch = (nextMode: AuthModeTab) => {
    setTab(nextMode);
    setLocalError(null);
    clearError();
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setLocalError(null);
    setSubmitting(true);
    try {
      if (mode === 'cognito' || tab === 'signin') {
        await signIn({ email, password });
      } else {
        await signUp({ name, email, password });
      }
      // Cognito may have moved to the NEW_PASSWORD_REQUIRED challenge screen.
      if (mode !== 'cognito' || tab === 'signup') {
        navigate(redirectTo, { replace: true });
      }
    } catch {
      // Error is stored and displayed via AuthContext.
    } finally {
      setSubmitting(false);
    }
  };

  const handleNewPassword = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setLocalError(null);
    if (newPassword.length < 8) {
      setLocalError('New password must be at least 8 characters.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setLocalError('The two passwords do not match.');
      return;
    }
    setSubmitting(true);
    try {
      await completeNewPassword(newPassword);
    } catch {
      // Error is displayed via AuthContext; the challenge remains for another attempt.
    } finally {
      setSubmitting(false);
    }
  };

  const handleDemo = async (token: 'demo-a' | 'demo-b') => {
    setLocalError(null);
    setSubmitting(true);
    try {
      await signInDemo(token);
      navigate(redirectTo, { replace: true });
    } catch {
      // Error is displayed via AuthContext.
    } finally {
      setSubmitting(false);
    }
  };

  const displayedError = localError ?? error;

  return (
    <div className="auth-layout">
      <section className="auth-card" aria-labelledby="auth-heading">
        <div className="auth-header">
          <div className="brand-mark" aria-hidden="true">
            <BrandIcon size={20} />
          </div>
          <h1 id="auth-heading" className="brand" style={{ fontSize: '1.6rem' }}>
            Andaaz Se
          </h1>
          <p className="auth-subtitle">
            {pendingChallenge
              ? 'Your account needs a new password before you can continue.'
              : mode === 'demo'
                ? 'Choose a local demo account. Both work only against the demo backend.'
                : tab === 'signin'
                  ? 'Sign in to turn kitchen recordings into written recipes.'
                  : 'Create a local mock account to save and share recipes.'}
          </p>
        </div>

        {displayedError && (
          <div className="alert alert-error" role="alert">
            {displayedError}
          </div>
        )}

        {pendingChallenge ? (
          <form className="auth-form" onSubmit={handleNewPassword} noValidate>
            <p className="field-hint">
              Signed in as <strong>{pendingChallenge.username}</strong>. Choose a new password.
            </p>
            <div className="field">
              <label htmlFor="auth-new-password" className="field-label">
                New password
              </label>
              <input
                id="auth-new-password"
                type="password"
                className="field-input"
                autoComplete="new-password"
                placeholder="At least 8 characters"
                aria-describedby="new-password-hint"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                required
              />
              <p className="field-hint" id="new-password-hint">
                Use at least 8 characters with uppercase and lowercase letters, a number and a symbol.
              </p>
            </div>
            <div className="field">
              <label htmlFor="auth-confirm-password" className="field-label">
                Confirm new password
              </label>
              <input
                id="auth-confirm-password"
                type="password"
                className="field-input"
                autoComplete="new-password"
                placeholder="Repeat the new password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
              />
            </div>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? 'Saving password…' : 'Set new password'}
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              disabled={submitting}
              onClick={cancelChallenge}
            >
              Cancel
            </button>
          </form>
        ) : mode === 'demo' ? (
          <div className="auth-form">
            {DEMO_ACCOUNTS.map((account) => (
              <button
                key={account.token}
                type="button"
                className="btn btn-primary"
                disabled={submitting}
                onClick={() => void handleDemo(account.token)}
              >
                Continue as {account.name}
              </button>
            ))}
            <p className="field-hint">
              Demo accounts work only with <code>VITE_DEMO=true</code> against the local demo
              backend on port 5000.
            </p>
          </div>
        ) : (
          <>
            <form className="auth-form" onSubmit={handleSubmit} noValidate>
              {isSelfSignUpEnabled && tab === 'signup' && (
                <div className="field">
                  <label htmlFor="auth-name" className="field-label">
                    Full name
                  </label>
                  <input
                    id="auth-name"
                    type="text"
                    className="field-input"
                    autoComplete="name"
                    placeholder="e.g. Priya Sharma"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    required
                  />
                </div>
              )}

              <div className="field">
                <label htmlFor="auth-email" className="field-label">
                  Email address
                </label>
                <input
                  id="auth-email"
                  type="email"
                  className="field-input"
                  autoComplete="email"
                  placeholder="you@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
              </div>

              <div className="field">
                <label htmlFor="auth-password" className="field-label">
                  Password
                </label>
                <input
                  id="auth-password"
                  type="password"
                  className="field-input"
                  autoComplete={tab === 'signin' ? 'current-password' : 'new-password'}
                  placeholder={mode === 'cognito' ? 'Enter your password' : 'At least 6 characters'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
              </div>

              <button type="submit" className="btn btn-primary" disabled={submitting}>
                {submitting
                  ? tab === 'signin'
                    ? 'Signing in…'
                    : 'Creating account…'
                  : tab === 'signin'
                    ? 'Sign in'
                    : 'Create account'}
              </button>
            </form>

            {isSelfSignUpEnabled ? (
              <div className="auth-switch">
                {tab === 'signin' ? (
                  <>
                    New to Andaaz Se?{' '}
                    <button type="button" onClick={() => handleModeSwitch('signup')}>
                      Create an account
                    </button>
                  </>
                ) : (
                  <>
                    Already have an account?{' '}
                    <button type="button" onClick={() => handleModeSwitch('signin')}>
                      Sign in
                    </button>
                  </>
                )}
              </div>
            ) : (
              <p className="field-hint">
                New to Andaaz Se? Ask the team for an invitation. Sign in with your email and
                temporary password, then choose a new password.
              </p>
            )}

            {isSelfSignUpEnabled && (
              <p className="auth-note">
                <strong>Local mock mode:</strong> any valid email and a 6+ character password signs
                you in locally. No request is sent to a server.
              </p>
            )}
          </>
        )}
      </section>
    </div>
  );
}
