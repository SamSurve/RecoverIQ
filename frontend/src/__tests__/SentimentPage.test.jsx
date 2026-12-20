import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { managerApi } from '../api/client';
import { AuthContext } from '../context/AuthContext';
import { SentimentPage } from '../pages/manager/SentimentPage';

vi.mock('../api/client', async () => {
  const actual = await vi.importActual('../api/client');
  return {
    ...actual,
    managerApi: {
      getSentiment: vi.fn(),
    },
  };
});

vi.mock('../components/SentimentMap', () => ({
  SentimentMap: ({ groups, level }) => (
    <div data-testid="sentiment-map-mock">
      Map ({level}): {groups.filter((g) => !g.suppressed).map((g) => g.label).join(', ')}
    </div>
  ),
}));

function renderPage() {
  return render(
    <AuthContext.Provider value={{ token: 'mgr-jwt', user: { id: 1, role: 'EXECUTIVE' } }}>
      <MemoryRouter>
        <SentimentPage />
      </MemoryRouter>
    </AuthContext.Provider>,
  );
}

describe('SentimentPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('shows loading, error with Retry, and empty states', async () => {
    let rejectCall;
    managerApi.getSentiment.mockReturnValueOnce(
      new Promise((_, reject) => {
        rejectCall = reject;
      }),
    );
    renderPage();

    expect(screen.getByLabelText('Loading sentiment summary')).toBeInTheDocument();
    rejectCall(new Error('Sentiment service offline.'));

    await waitFor(() => {
      expect(screen.getByText('Unable to load sentiment summary.')).toBeInTheDocument();
    });

    managerApi.getSentiment.mockResolvedValueOnce({
      level: 'state',
      min_notes: 3,
      mood_rule: 'Rule text',
      groups: [],
      cases: [],
    });
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    await waitFor(() => {
      expect(screen.getByText(/No borrower notes found/i)).toBeInTheDocument();
    });
  });

  it('renders disclaimer, visible and privacy-suppressed groups, and switches to Case view', async () => {
    managerApi.getSentiment
      .mockResolvedValueOnce({
        level: 'state',
        min_notes: 3,
        mood_rule: 'POSITIVE when >= 50%',
        coord_source_note: 'Mean of matching pin-code centres.',
        unmapped_count: 0,
        groups: [
          {
            label: 'Maharashtra',
            state: 'Maharashtra',
            suppressed: false,
            note_count: 10,
            share_positive: 0.5,
            share_neutral: 0.2,
            share_negative: 0.3,
            average_score: 0.2,
            mood: 'POSITIVE',
            lat: 19.5,
            lng: 74.1,
          },
          {
            label: 'Gujarat',
            state: 'Gujarat',
            suppressed: true,
            privacy_message: 'Not enough notes to show (privacy minimum)',
            note_count: null,
          },
        ],
        cases: [],
      })
      .mockResolvedValueOnce({
        level: 'case',
        min_notes: 3,
        mood_rule: 'POSITIVE when >= 50%',
        coord_source_note: 'Pin-code CSV lookup only.',
        unmapped_count: 0,
        groups: [],
        cases: [
          {
            case_id: 1,
            case_reference: 'CASE-0001',
            borrower_first_name: 'Ramesh',
            city: 'Pune',
            state: 'Maharashtra',
            latest_sentiment: 'NEUTRAL',
            latest_language: 'mr',
            latest_source: 'VOICE',
            latest_note_at: '2026-12-20T09:00:00Z',
          },
        ],
      });

    renderPage();
    await waitFor(() => {
      expect(screen.getByText('Maharashtra')).toBeInTheDocument();
    });
    expect(
      screen.getByText(/Rule-based sentiment from agents' notes\. Starter lexicon\./i),
    ).toBeInTheDocument();
    expect(screen.getByText('Not enough notes to show (privacy minimum)')).toBeInTheDocument();
    expect(screen.getByTestId('sentiment-map-mock')).toHaveTextContent('Maharashtra');
    expect(screen.getByTestId('sentiment-map-mock')).not.toHaveTextContent('Gujarat');

    fireEvent.click(screen.getByRole('button', { name: 'Case' }));
    await waitFor(() => {
      expect(screen.getByText('CASE-0001')).toBeInTheDocument();
    });
    expect(screen.getByText('Ramesh')).toBeInTheDocument();
    expect(screen.getByText('Marathi')).toBeInTheDocument();
    expect(screen.getByText('Voice')).toBeInTheDocument();
  });
});
