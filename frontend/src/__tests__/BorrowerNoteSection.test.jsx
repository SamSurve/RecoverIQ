import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { agentApi } from '../api/client';
import { BorrowerNoteSection } from '../components/BorrowerNoteSection';

vi.mock('../api/client', async () => {
  const actual = await vi.importActual('../api/client');
  return {
    ...actual,
    agentApi: {
      createNote: vi.fn(),
    },
  };
});

describe('BorrowerNoteSection', () => {
  const originalSpeech = window.SpeechRecognition;
  const originalWebkitSpeech = window.webkitSpeechRecognition;

  beforeEach(() => {
    vi.clearAllMocks();
    delete window.SpeechRecognition;
    delete window.webkitSpeechRecognition;
  });

  afterEach(() => {
    if (originalSpeech === undefined) {
      delete window.SpeechRecognition;
    } else {
      window.SpeechRecognition = originalSpeech;
    }
    if (originalWebkitSpeech === undefined) {
      delete window.webkitSpeechRecognition;
    } else {
      window.webkitSpeechRecognition = originalWebkitSpeech;
    }
  });

  it('shows unavailable message when browser lacks SpeechRecognition and still saves typed note with double-submit guard', async () => {
    let resolveSave;
    agentApi.createNote.mockReturnValue(
      new Promise((resolve) => {
        resolveSave = resolve;
      }),
    );
    const onPrefill = vi.fn();

    render(
      <BorrowerNoteSection
        token="jwt-1"
        caseId="1"
        defaultLanguage="mr"
        onPrefillPromise={onPrefill}
      />,
    );

    expect(screen.getByText(/Audio is never recorded or stored/i)).toBeInTheDocument();
    expect(screen.getByText(/Chrome or Edge may send speech/i)).toBeInTheDocument();
    expect(screen.getByText(/starter lexicon/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Voice' }));
    expect(
      screen.getByText('Voice input is not available in this browser. Type the note instead.'),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Borrower's own words"), {
      target: { value: 'पैसे शुक्रवारी देईन' },
    });
    fireEvent.change(screen.getByLabelText('Reason (optional)'), {
      target: { value: 'FORGOT' },
    });
    fireEvent.change(screen.getByLabelText(/Stated promised date/i), {
      target: { value: '2026-12-25' },
    });

    const saveBtn = screen.getByRole('button', { name: 'Save note' });
    fireEvent.click(saveBtn);
    fireEvent.click(saveBtn);
    expect(agentApi.createNote).toHaveBeenCalledTimes(1);
    expect(agentApi.createNote).toHaveBeenCalledWith(
      'jwt-1',
      '1',
      expect.objectContaining({
        text: 'पैसे शुक्रवारी देईन',
        language: 'mr',
        source: 'TYPED',
        reason_code: 'FORGOT',
        stated_promise_date: '2026-12-25',
        client_action_id: expect.stringMatching(/^[0-9a-f-]{36}$/i),
        captured_at: expect.any(String),
      }),
    );

    resolveSave({
      id: 10,
      text: 'पैसे शुक्रवारी देईन',
      language: 'mr',
      source: 'TYPED',
      reason_code: 'FORGOT',
      stated_promise_date: '2026-12-25',
      sentiment: 'POSITIVE',
      created_at: '2026-12-20T09:00:00Z',
    });

    await waitFor(() => {
      expect(screen.getByText('Note saved')).toBeInTheDocument();
    });
    expect(screen.getByText('Positive')).toBeInTheDocument();
    const prefillBtn = screen.getByRole('button', { name: /Create promise from this note/i });
    fireEvent.click(prefillBtn);
    expect(onPrefill).toHaveBeenCalledWith('2026-12-25', 'पैसे शुक्रवारी देईन');
  });

  it('inserts editable speech transcript and marks source VOICE only when captured from speech', async () => {
    let instance;
    class MockSpeechRecognition {
      constructor() {
        instance = this;
        this.lang = '';
        this.interimResults = false;
        this.continuous = false;
      }

      start() {
        if (this.onstart) this.onstart();
      }

      stop() {
        if (this.onend) this.onend();
      }

      abort() {}
    }

    window.SpeechRecognition = MockSpeechRecognition;
    agentApi.createNote.mockResolvedValue({
      id: 11,
      text: 'पैसे उद्या नक्की देईन',
      language: 'mr',
      source: 'VOICE',
      sentiment: 'POSITIVE',
      created_at: '2026-12-20T09:05:00Z',
    });

    render(<BorrowerNoteSection token="jwt-1" caseId="1" defaultLanguage="mr" />);

    fireEvent.click(screen.getByRole('button', { name: 'Voice' }));
    expect(instance.lang).toBe('mr-IN');
    expect(screen.getByRole('button', { name: 'Stop' })).toBeInTheDocument();

    // Emit a final transcript and confirm textarea is editable before save.
    act(() => {
      instance.onresult({
        results: [{ isFinal: true, 0: { transcript: 'पैसे उद्या देईन' } }],
      });
    });

    const box = await screen.findByLabelText("Borrower's own words");
    await waitFor(() => {
      expect(box).toHaveValue('पैसे उद्या देईन');
    });
    expect(screen.getByText('Voice transcript')).toBeInTheDocument();

    // Agent edits the transcript before saving -> still labelled VOICE.
    fireEvent.change(box, { target: { value: 'पैसे उद्या नक्की देईन' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save note' }));

    await waitFor(() => {
      expect(agentApi.createNote).toHaveBeenCalledWith(
        'jwt-1',
        '1',
        expect.objectContaining({
          text: 'पैसे उद्या नक्की देईन',
          language: 'mr',
          source: 'VOICE',
          reason_code: null,
          stated_promise_date: null,
          client_action_id: expect.stringMatching(/^[0-9a-f-]{36}$/i),
          captured_at: expect.any(String),
        }),
      );
    });

    // Clearing speech text and typing fresh resets source to TYPED.
    fireEvent.change(box, { target: { value: '' } });
    fireEvent.change(box, { target: { value: 'Typed follow-up note' } });
    expect(screen.getByText('Typed')).toBeInTheDocument();
  });
});
