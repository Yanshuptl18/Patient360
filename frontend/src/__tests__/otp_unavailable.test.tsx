// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import '@testing-library/jest-dom';
import { AuthProvider } from '../features/auth/AuthContext';
import { LoginModal } from '../features/auth/LoginModal';

describe('LoginModal Production OTP Unavailable Handling', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it('displays clear error message when backend returns 503 OTP_UNAVAILABLE', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/api/v1/auth/demo-roles')) {
        return new Response(JSON.stringify({ demo_mode: false, roles: [] }), { status: 200 });
      }
      if (url.includes('/api/v1/auth/otp/request')) {
        return new Response(
          JSON.stringify({
            error: {
              code: 'OTP_UNAVAILABLE',
              message:
                'Email OTP authentication is unavailable in production because no email delivery provider is configured.',
            },
          }),
          { status: 503 }
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <AuthProvider>
        <LoginModal isOpen={true} onClose={() => {}} />
      </AuthProvider>
    );

    fireEvent.click(screen.getByText('Email OTP Login'));
    const emailInput = screen.getByPlaceholderText('physician@hospital.org');
    fireEvent.change(emailInput, { target: { value: 'clinician@hospital.org' } });
    fireEvent.click(screen.getByText('Send Passcode'));

    await waitFor(() => {
      expect(
        screen.getByText(/Email OTP authentication is unavailable in production/i)
      ).toBeInTheDocument();
    });
  });
});
