// @vitest-environment jsdom
import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { ErrorBoundary } from '../components/ErrorBoundary';
import { HealthStatus } from '../components/HealthStatus';
import api from '../services/api';

const FaultyComponent: React.FC<{ shouldThrow?: boolean }> = ({ shouldThrow }) => {
  if (shouldThrow) {
    throw new Error('Simulated medical component failure');
  }
  return <div>Clinical View Ready</div>;
};

describe('Frontend Component Resilience & Error Boundary', () => {
  it('renders children normally when no exception is thrown', () => {
    render(
      <ErrorBoundary>
        <FaultyComponent shouldThrow={false} />
      </ErrorBoundary>
    );

    expect(screen.getByText('Clinical View Ready')).toBeDefined();
  });

  it('renders clinical recovery UI when child throws an exception', () => {
    // Suppress console.error for expected caught error
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {});

    render(
      <ErrorBoundary>
        <FaultyComponent shouldThrow={true} />
      </ErrorBoundary>
    );

    expect(screen.getByText('Workspace Recovery')).toBeDefined();
    expect(screen.getByText('Reload Interface')).toBeDefined();
    expect(screen.getByText('Reset to Clean Session')).toBeDefined();

    spy.mockRestore();
  });
});

describe('HealthStatus cold-start and consistency states', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('shows CHECKING for header and all components while initial request is pending', () => {
    vi.spyOn(api.system, 'getHealth').mockImplementation(() => new Promise(() => {}));

    render(<HealthStatus />);

    expect(screen.queryByText('OPERATIONAL')).toBeNull();
    expect(screen.queryByText('OFFLINE')).toBeNull();
    expect(screen.getAllByText('CHECKING').length).toBe(5);
  });

  it('shows OPERATIONAL only when all components are UP', async () => {
    vi.spyOn(api.system, 'getHealth').mockResolvedValue({
      status: 'HEALTHY',
      environment: 'production',
      version: '0.1.0',
      uptime_seconds: 120,
      timestamp: '2026-12-22T00:00:00Z',
      components: {
        database: { status: 'UP', latency_ms: 42, message: 'OK' },
        vector_store: { status: 'UP', latency_ms: 55, message: 'OK' },
        storage: { status: 'UP', latency_ms: 1, message: 'OK' },
        llm_provider: { status: 'UP', latency_ms: 210, message: 'OK' },
      },
    });

    render(<HealthStatus />);

    await waitFor(() => {
      expect(screen.getAllByText('OPERATIONAL').length).toBe(5);
    });
  });

  it('shows DEGRADED in header if any component is DOWN even if backend says HEALTHY', async () => {
    vi.spyOn(api.system, 'getHealth').mockResolvedValue({
      status: 'HEALTHY',
      environment: 'production',
      version: '0.1.0',
      uptime_seconds: 120,
      timestamp: '2026-12-22T00:00:00Z',
      components: {
        database: { status: 'UP', latency_ms: 42, message: 'OK' },
        vector_store: { status: 'UP', latency_ms: 55, message: 'OK' },
        storage: { status: 'DOWN', latency_ms: 1, message: 'Missing dir' },
        llm_provider: { status: 'UP', latency_ms: 210, message: 'OK' },
      },
    });

    render(<HealthStatus />);

    await waitFor(() => {
      expect(screen.getByText('DEGRADED')).toBeDefined();
      expect(screen.getByText('OFFLINE')).toBeDefined();
    });
  });

  it('shows OFFLINE and service notice when health fetch fails', async () => {
    vi.spyOn(api.system, 'getHealth').mockRejectedValue(new Error('Network down'));

    render(<HealthStatus />);

    await waitFor(() => {
      expect(screen.getByText('OFFLINE')).toBeDefined();
      expect(screen.getByText('Service Notice')).toBeDefined();
    });
  });
});
