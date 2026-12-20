import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom';
import { DEMO_BASE_URL, getApiMode } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import { BookIcon, BrandIcon, GlobeIcon, LogOutIcon, UploadIcon } from './Icons';

const NAV_TABS = [
  { to: '/my-recipes', label: 'My recipes', Icon: BookIcon },
  { to: '/other-recipes', label: 'Other recipes', Icon: GlobeIcon },
  { to: '/upload', label: 'Upload', Icon: UploadIcon },
] as const;

export function AppShell() {
  const { user, signOut } = useAuth();
  const navigate = useNavigate();
  const apiMode = getApiMode();

  const handleSignOut = async () => {
    await signOut();
    navigate('/login', { replace: true });
  };

  return (
    <div className="app-shell">
      <a href="#main-content" className="skip-link no-print">
        Skip to main content
      </a>

      {apiMode === 'mock' && (
        <div className="mock-banner" role="note">
          Mock data mode — in-memory backend only. Set <code>VITE_DEMO=true</code> for the local
          demo Flask or <code>VITE_USE_MOCK=false</code> with <code>VITE_API_BASE_URL</code> for
          AWS.
        </div>
      )}
      {apiMode === 'demo' && (
        <div className="mock-banner" role="note">
          Demo mode — local Flask demo backend at <code>{DEMO_BASE_URL}</code> using accounts{' '}
          <code>demo-a</code> / <code>demo-b</code>.
        </div>
      )}

      <header className="topbar">
        <div className="topbar-inner">
          <Link to="/my-recipes" className="brand">
            <span className="brand-mark" aria-hidden="true">
              <BrandIcon size={18} />
            </span>
            <span>Andaaz Se</span>
          </Link>

          <div className="topbar-user">
            {user && <span className="topbar-username">{user.name}</span>}
            <button type="button" className="btn btn-secondary btn-sm" onClick={handleSignOut}>
              <LogOutIcon size={14} />
              <span>Sign out</span>
            </button>
          </div>
        </div>
      </header>

      <nav className="tab-nav" aria-label="Primary navigation">
        <div className="tab-nav-inner">
          {NAV_TABS.map(({ to, label, Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) => `tab-link${isActive ? ' active' : ''}`}
            >
              <Icon size={16} />
              <span>{label}</span>
            </NavLink>
          ))}
        </div>
      </nav>

      <main id="main-content" className="app-main" tabIndex={-1}>
        <Outlet />
      </main>
    </div>
  );
}
