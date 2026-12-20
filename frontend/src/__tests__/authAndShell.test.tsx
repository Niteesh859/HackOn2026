import { beforeEach, describe, expect, it } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { AppRoutes } from '../App';
import { AuthProvider } from '../auth/AuthContext';

function renderAt(path: string) {
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </AuthProvider>,
  );
}

describe('Auth guard and AppShell', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it('redirects signed-out users to the login screen', async () => {
    renderAt('/my-recipes');
    expect(await screen.findByRole('heading', { name: 'Andaaz Se' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument();
  });

  it('signs in, renders the AppShell with three tabs, and signs out', async () => {
    const user = userEvent.setup();
    renderAt('/my-recipes');

    await screen.findByRole('button', { name: 'Sign in' });
    await user.type(screen.getByLabelText('Password'), 'secret123');
    await user.type(screen.getByLabelText(/email address/i), 'demo@andaazse.app');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));


    expect(await screen.findByRole('link', { name: 'My recipes' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Other recipes' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Upload' })).toBeInTheDocument();
    expect(screen.getByText('Demo Cook')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Skip to main content' })).toHaveAttribute(
      'href',
      '#main-content',
    );
    expect(screen.getByRole('main')).toHaveAttribute('id', 'main-content');

    await user.click(screen.getByRole('button', { name: 'Sign out' }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument();
    });
  });
});
