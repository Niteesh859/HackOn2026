import { useState, type FormEvent } from 'react';
import { AuthError, requestAccount } from './authClient';
import { useAuth } from './AuthContext';

const labels = {
  signin: 'Sign in',
  signup: 'Create account',
  verify: 'Verify email',
  forgot: 'Send reset code',
  reset: 'Reset password',
};
type Screen = keyof typeof labels;

export function CognitoForm() {
  const { signIn, clearError } = useAuth();
  const [screen, setScreen] = useState<Screen>('signin');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [visible, setVisible] = useState(false);
  const needsCode = screen === 'verify' || screen === 'reset';
  const newPassword = screen === 'signup' || screen === 'reset';

  function go(next: Screen, message = '') {
    clearError();
    setError('');
    setPassword('');
    setCode('');
    setVisible(false);
    setNotice(message);
    setScreen(next);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError('');
    setNotice('');
    setBusy(true);
    try {
      switch (screen) {
        case 'signin':
          await signIn({ email, password });
          break;
        case 'signup': {
          const result = await requestAccount(email, { action: 'SignUp', password });
          if (result.UserConfirmed) go('signin', 'Account created. Sign in to continue.');
          else go('verify', 'Check your inbox for a verification code.');
          break;
        }
        case 'verify':
          await requestAccount(email, { action: 'ConfirmSignUp', code });
          go('signin', 'Email verified. Sign in with your new account.');
          break;
        case 'forgot':
          await requestAccount(email, { action: 'ForgotPassword' });
          go('reset', 'If your account is eligible, a reset code is on its way.');
          break;
        case 'reset':
          await requestAccount(email, { action: 'ConfirmForgotPassword', code, password });
          go('signin', 'Password updated. Sign in with your new password.');
      }
    } catch (err) {
      if (err instanceof AuthError && err.code === 'UserNotConfirmedException') {
        go('verify', 'Verify your email to finish signing in. You can request another code below.');
      } else if (err instanceof AuthError && err.code === 'PasswordResetRequiredException') {
        go('forgot', 'Reset your password to continue.');
      } else {
        setError(err instanceof Error ? err.message : 'Please try again.');
      }
    } finally {
      setBusy(false);
    }
  }

  async function resend() {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await requestAccount(email, { action: screen === 'reset' ? 'ForgotPassword' : 'ResendConfirmationCode' });
      setCode('');
      setNotice('New code requested. Check your inbox and spam folder.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Please try again.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="auth-form" onSubmit={submit} aria-busy={busy}>
      <h2 className="account-title">{screen === 'forgot' ? 'Forgot your password?' : labels[screen]}</h2>
      {notice && <p className="account-notice" role="status">{notice}</p>}
      {error && <div className="alert alert-error" role="alert">{error}</div>}
      <div className="field">
        <label className="field-label" htmlFor="account-email">Email address</label>
        <input id="account-email" className="field-input" type="email" autoComplete="username"
          required value={email} readOnly={needsCode} disabled={busy}
          onChange={(e) => setEmail(e.target.value)} />
      </div>
      {needsCode && (
        <div className="field">
          <label className="field-label" htmlFor="account-code">Email code</label>
          <input id="account-code" className="field-input" autoComplete="one-time-code" inputMode="numeric"
            required pattern="[0-9]{6}" title="Enter the six digits from your email" maxLength={6}
            disabled={busy} value={code} onChange={(e) => setCode(e.target.value)} />
        </div>
      )}
      {(screen === 'signin' || newPassword) && (
        <div className="field">
          <div className="account-label">
            <label className="field-label" htmlFor="account-password">{screen === 'reset' ? 'New password' : 'Password'}</label>
            <button type="button" className="account-link" disabled={busy} onClick={() => setVisible(!visible)}>
              {visible ? 'Hide password' : 'Show password'}
            </button>
          </div>
          <input id="account-password" className="field-input" type={visible ? 'text' : 'password'}
            required disabled={busy} autoComplete={newPassword ? 'new-password' : 'current-password'}
            minLength={newPassword ? 8 : undefined} aria-describedby={newPassword ? 'password-help' : undefined}
            value={password} onChange={(e) => setPassword(e.target.value)} />
          {newPassword && <p className="field-hint" id="password-help">
            Use at least 8 characters with uppercase and lowercase letters, a number and a symbol.
          </p>}
        </div>
      )}
      <button className="btn btn-primary" type="submit" disabled={busy}>{busy ? 'Please wait…' : labels[screen]}</button>
      {screen === 'signin' ? (
        <>
          <button type="button" className="account-link" disabled={busy} onClick={() => go('forgot')}>Forgot password?</button>
          <div className="account-footer">New to Andaaz Se?{' '}
            <button type="button" className="account-link" disabled={busy} onClick={() => go('signup')}>Create an account</button>
          </div>
        </>
      ) : (
        <div className="account-footer">
          {needsCode && <button type="button" className="account-link" disabled={busy} onClick={resend}>Resend code</button>}
          <button type="button" className="account-link" disabled={busy} onClick={() => go('signin')}>Back to sign in</button>
        </div>
      )}
    </form>
  );
}
