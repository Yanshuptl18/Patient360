import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import api, { ApiError } from '../services/api';

describe('Centralized API Service and Error Handling', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('instantiates ApiError with status code and error message', () => {
    const error = new ApiError('Patient record not found', 404, 'ENTITY_NOT_FOUND', {
      resource: 'SYNTH-99999',
    });

    expect(error.name).toBe('ApiError');
    expect(error.message).toBe('Patient record not found');
    expect(error.statusCode).toBe(404);
    expect(error.code).toBe('ENTITY_NOT_FOUND');
    expect(error.details).toEqual({ resource: 'SYNTH-99999' });
  });

  it('handles network error fallback with zero status code', () => {
    const networkError = new ApiError('Network connection lost', 0, 'NETWORK_ERROR');
    expect(networkError.statusCode).toBe(0);
    expect(networkError.code).toBe('NETWORK_ERROR');
  });

  it('generates backend-aligned document download URL', () => {
    expect(api.documents.getDownloadUrl('doc-123')).toBe('/api/v1/documents/doc-123/download');
  });

  it('signals session expiry on 401 and never persists a refresh token', async () => {
    const listener = vi.fn();
    window.addEventListener('patient360:auth-expired', listener);

    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ error: { code: 'UNAUTHORIZED', message: 'expired' } }), {
          status: 401,
          headers: { 'Content-Type': 'application/json' },
        })
      )
    );

    await expect(api.patients.list()).rejects.toBeInstanceOf(ApiError);
    expect(listener).toHaveBeenCalledTimes(1);

    // Refresh tokens must never be written to browser-accessible storage.
    const keys = Array.from({ length: localStorage.length }, (_, index) => localStorage.key(index));
    expect(keys.some((key) => key?.toLowerCase().includes('refresh'))).toBe(false);
    expect(localStorage.getItem('patient360_refresh_token')).toBeNull();

    window.removeEventListener('patient360:auth-expired', listener);
  });
});
