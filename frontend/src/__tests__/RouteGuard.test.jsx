import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { RouteGuard } from '../components/RouteGuard';
import { AuthContext } from '../context/AuthContext';

function renderWithAuth(authValue, initialEntry = '/agent') {
  return render(
    <AuthContext.Provider value={authValue}>
      <MemoryRouter initialEntries={[initialEntry]}>
        <Routes>
          <Route path="/login" element={<p>Login screen</p>} />
          <Route path="/dashboard" element={<p>Manager placeholder</p>} />
          <Route
            path="/agent"
            element={
              <RouteGuard allowedRoles={['AGENT']}>
                <p>Agent worklist</p>
              </RouteGuard>
            }
          />
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>,
  );
}

describe('RouteGuard', () => {
  it('redirects unauthenticated visitors to /login', () => {
    renderWithAuth({
      isAuthenticated: false,
      initializing: false,
      user: null,
    });
    expect(screen.getByText('Login screen')).toBeInTheDocument();
  });

  it('redirects non-agent roles away from agent routes', () => {
    renderWithAuth({
      isAuthenticated: true,
      initializing: false,
      user: { id: 2, username: 'l2manager', role: 'L2_MANAGER' },
    });
    expect(screen.getByText('Manager placeholder')).toBeInTheDocument();
  });

  it('renders protected content for an authorized AGENT', () => {
    renderWithAuth({
      isAuthenticated: true,
      initializing: false,
      user: { id: 4, username: 'agent1', role: 'AGENT' },
    });
    expect(screen.getByText('Agent worklist')).toBeInTheDocument();
  });
});
