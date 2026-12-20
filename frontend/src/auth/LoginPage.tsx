import { useState, type FormEvent } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { BrandIcon } from '../components/Icons';
import { isMockAuthEnabled } from './authClient';
import { useAuth } from './AuthContext';

type AuthMode = 'signin' | 'signup';

interface RedirectState {
  from?: { pathname?: string };
}

export function LoginPage() {
  const { isAuthenticated, isLoading, signIn, signUp, error, clearError } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [mode, setMode] = useState<AuthMode>('signin');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const redirectTo = (location.state as RedirectState | null)?.from?.pathname || '/my-recipes';

  if (!isLoading && isAuthenticated) {
    return <Navigate to={redirectTo} replace />;
  }

  const handleModeSwitch = (nextMode: AuthMode) => {
    setMode(nextMode);
    clearError();
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitting(true);
    try {
      if (mode === 'signin') {
        await signIn({ email, password });
      } else {
        await signUp({ name, email, password });
      }
      navigate(redirectTo, { replace: true });
    } catch {
      // Error is stored and displayed via AuthContext
    } finally {
      setSubmitting(false);
    }
  };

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
            {mode === 'signin'
              ? 'Sign in to turn kitchen recordings into written recipes.'
              : 'Create an account to start saving and sharing recipes.'}
          </p>
        </div>

        {error && (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        )}

        <form className="auth-form" onSubmit={handleSubmit} noValidate>
          {mode === 'signup' && (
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
              autoComplete={mode === 'signin' ? 'current-password' : 'new-password'}
              placeholder="At least 6 characters"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>

          <button type="submit" className="btn btn-primary" disabled={submitting}>
            {submitting
              ? mode === 'signin'
                ? 'Signing in…'
                : 'Creating account…'
              : mode === 'signin'
                ? 'Sign in'
                : 'Create account'}
          </button>
        </form>

        <div className="auth-switch">
          {mode === 'signin' ? (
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

        {isMockAuthEnabled() && (
          <p className="auth-note">
            <strong>Development mock sign-in:</strong> Cognito is not configured yet, so any valid
            email and a 6+ character password signs you in locally.
          </p>
        )}
      </section>
    </div>
  );
}
