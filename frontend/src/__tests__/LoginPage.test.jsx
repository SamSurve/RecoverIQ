import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '../api/client';
import { AuthContext } from '../context/AuthContext';
import { LoginPage } from '../pages/LoginPage';

function renderLogin(loginImpl, authNotice = '') {
  return render(
    <AuthContext.Provider
      value={{
        isAuthenticated: false,
        initializing: false,
        user: null,
        authNotice,
        clearAuthNotice: vi.fn(),
        login: loginImpl,
      }}
    >
      <MemoryRouter initialEntries={['/login']}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/agent" element={<p>Agent home</p>} />
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>,
  );
}

describe('LoginPage', () => {
  it('shows a generic error for wrong credentials (401)', async () => {
    const login = vi.fn().mockRejectedValue(new ApiError(401, 'Invalid username or password.'));
    renderLogin(login);

    fireEvent.change(screen.getByLabelText('Username'), { target: { value: 'agent1' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'Wrong@123' } });
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Invalid username or password.');
    });
  });

  it('shows a clear lockout warning when account is locked (423)', async () => {
    const login = vi.fn().mockRejectedValue(
      new ApiError(423, 'Account is temporarily locked due to repeated failed login attempts.'),
    );
    renderLogin(login);

    fireEvent.change(screen.getByLabelText('Username'), { target: { value: 'agent1' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'Wrong@123' } });
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/temporarily locked/i);
    });
  });

  it('displays the idle-logout notice when redirected back to login', () => {
    renderLogin(vi.fn(), 'You were signed out after 15 minutes of inactivity.');
    expect(screen.getByRole('status')).toHaveTextContent(/15 minutes of inactivity/i);
  });
});
