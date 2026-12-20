import { act, render, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { agentApi, authApi } from '../api/client';
import { AuthProvider, useAuth } from '../context/AuthContext';
import { OfflineProvider, useOffline } from '../context/OfflineContext';
import {
  clearAllOfflineData,
  readDecryptedSyncToken,
  resetIndexedDbConnectionForTests,
} from '../offline/idb';
import { installMockIndexedDB } from './helpers/mockIndexedDB';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    authApi: {
      ...actual.authApi,
      login: vi.fn(),
      logout: vi.fn(),
      me: vi.fn(),
      refresh: vi.fn(),
    },
    agentApi: {
      ...actual.agentApi,
      syncBatch: vi.fn(),
    },
  };
});

function Probe({ onReady }) {
  const auth = useAuth();
  const offline = useOffline();
  onReady({ auth, offline });
  return null;
}

describe('Module 9B sync token storage, logout revocation, and offline outbox sync', () => {
  beforeEach(async () => {
    vi.clearAllMocks();
    sessionStorage.clear();
    localStorage.clear();
    resetIndexedDbConnectionForTests();
    installMockIndexedDB();
    await clearAllOfflineData();
  });

  it('stores sync_token out of sessionStorage/localStorage, uses it for syncBatch, and revokes on logout', async () => {
    authApi.login.mockResolvedValue({
      access_token: 'short-access-15m',
      sync_token: 'scoped-sync-8h',
      expires_in: 900,
      sync_expires_in: 28800,
      user: { id: 4, username: 'agent1', full_name: 'Agent One', role: 'AGENT', pin_codes: ['411030'] },
    });
    authApi.logout.mockResolvedValue({ message: 'Logged out successfully.' });
    agentApi.syncBatch.mockResolvedValue({
      total: 1,
      applied: 1,
      duplicate_ignored: 0,
      rejected: 0,
      results: [
        {
          client_action_id: '11111111-1111-4111-8111-111111111111',
          type: 'CALL',
          case_id: 1,
          status: 'APPLIED',
          entity_id: 99,
          recorded_offline: true,
        },
      ],
    });

    let ctx = null;
    render(
      <AuthProvider>
        <OfflineProvider>
          <Probe onReady={(val) => { ctx = val; }} />
        </OfflineProvider>
      </AuthProvider>,
    );

    await act(async () => {
      await ctx.auth.login('agent1', 'Demo@123');
    });

    // sync_token must NEVER appear in sessionStorage or localStorage.
    expect(sessionStorage.getItem('recoveriq.token')).toBe('short-access-15m');
    expect(JSON.stringify(Object.entries(sessionStorage))).not.toContain('scoped-sync-8h');
    expect(localStorage.length).toBe(0);
    expect(await readDecryptedSyncToken(4)).toBe('scoped-sync-8h');

    // Queue an action and sync -> uses the scoped sync_token (NOT the short access token).
    await act(async () => {
      await ctx.offline.queueAction({
        clientActionId: '11111111-1111-4111-8111-111111111111',
        type: 'CALL',
        caseId: 1,
        caseLabel: 'CASE-0001',
        payload: { outcome: 'No answer' },
      });
    });

    await act(async () => {
      await ctx.offline.syncNow({ manual: true });
    });

    expect(agentApi.syncBatch).toHaveBeenCalledWith(
      'scoped-sync-8h',
      expect.arrayContaining([
        expect.objectContaining({
          client_action_id: '11111111-1111-4111-8111-111111111111',
          type: 'CALL',
          case_id: 1,
        }),
      ]),
    );

    // Logout passes BOTH access token and sync token and wipes memory/IndexedDB.
    await act(async () => {
      await ctx.auth.logout('');
    });
    await waitFor(() => {
      expect(authApi.logout).toHaveBeenCalledWith('short-access-15m', 'scoped-sync-8h');
    });
    expect(await readDecryptedSyncToken(4)).toBeNull();
  });

  it('falls back to revoking sync_token directly if access_token already expired (401)', async () => {
    authApi.login.mockResolvedValue({
      access_token: 'expired-access',
      sync_token: 'still-valid-sync',
      expires_in: 900,
      sync_expires_in: 28800,
      user: { id: 4, username: 'agent1', full_name: 'Agent One', role: 'AGENT', pin_codes: ['411030'] },
    });
    const err401 = new Error('Token has expired.');
    err401.status = 401;
    authApi.logout
      .mockRejectedValueOnce(err401)
      .mockResolvedValueOnce({ message: 'Logged out successfully.' });

    let ctx = null;
    render(
      <AuthProvider>
        <OfflineProvider>
          <Probe onReady={(val) => { ctx = val; }} />
        </OfflineProvider>
      </AuthProvider>,
    );

    await act(async () => {
      await ctx.auth.login('agent1', 'Demo@123');
    });
    await act(async () => {
      await ctx.auth.logout('');
    });

    await waitFor(() => {
      expect(authApi.logout).toHaveBeenNthCalledWith(1, 'expired-access', 'still-valid-sync');
      expect(authApi.logout).toHaveBeenNthCalledWith(2, 'still-valid-sync', null);
    });
  });
});
