// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import '@testing-library/jest-dom';
import { AuthProvider } from '../features/auth/AuthContext';
import { LoginModal } from '../features/auth/LoginModal';

/**
 * Phase 9C product decision: the intended demo authentication path is the five predefined
 * demo accounts only. Email OTP, registration, and email-verification UI must not appear.
 */
describe('LoginModal demo-first authentication', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it('offers the five demo accounts and no OTP or registration workflow', () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ demo_mode: true, roles: [] }), { status: 200 }))
    );

    render(
      <AuthProvider>
        <LoginModal isOpen={true} onClose={() => {}} />
      </AuthProvider>
    );

    // The OTP / registration surfaces are gone from the demo flow.
    expect(screen.queryByText(/Email OTP Login/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Register New Clinician/i)).not.toBeInTheDocument();
    expect(screen.queryByPlaceholderText('physician@hospital.org')).not.toBeInTheDocument();

    // All five predefined demo personas are available as demo accounts.
    [
      'Doctor',
      'Nurse / Care Coordinator',
      'Hospital Administrator',
      'Patient',
      'System Administrator',
    ].forEach((name) => {
      expect(screen.getByText(name)).toBeInTheDocument();
    });
    expect(screen.getAllByText('Continue as Demo User')).toHaveLength(5);
  });
});
