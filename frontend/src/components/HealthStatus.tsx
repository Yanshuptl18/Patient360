import React, { useState, useEffect } from 'react';
import { Database, Cpu, HardDrive, RefreshCw, CheckCircle2, AlertTriangle, XCircle, Sparkles } from 'lucide-react';
import { HealthResponse } from '../types';
import api, { ApiError } from '../services/api';

function computeOverallStatus(health: HealthResponse | null, loading: boolean, error: string | null): string {
  if (error && !health) return 'DOWN';
  if (!health && loading) return 'CHECKING';
  if (!health) return 'DOWN';

  const statuses = [
    health.components?.database?.status,
    health.components?.vector_store?.status,
    health.components?.storage?.status,
    health.components?.llm_provider?.status,
  ];
  const anyDown = statuses.some((s) => s !== 'UP');
  const allDown = statuses.every((s) => s !== 'UP');

  if (allDown || health.status === 'UNHEALTHY') return 'UNHEALTHY';
  if (anyDown || health.status === 'DEGRADED') return 'DEGRADED';
  return health.status;
}

export const HealthStatus: React.FC = () => {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [lastChecked, setLastChecked] = useState<Date | null>(null);

  const fetchHealth = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.system.getHealth();
      setHealth(data);
      setLastChecked(new Date());
    } catch (err: unknown) {
      if (err instanceof ApiError && (err.statusCode === 502 || err.statusCode === 504)) {
        setError('Cloud service is warming up from free-tier standby. Rechecking in a few seconds...');
      } else {
        setError(err instanceof Error ? err.message : 'The service is temporarily unavailable.');
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchHealth();
    const interval = setInterval(fetchHealth, 15000);
    return () => clearInterval(interval);
  }, []);

  const getStatusBadge = (status?: string) => {
    switch (status) {
      case 'UP':
      case 'HEALTHY':
        return (
          <span className="inline-flex items-center space-x-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-emerald-50 text-emerald-700 border border-emerald-200 shrink-0">
            <CheckCircle2 className="w-3 h-3 text-emerald-600" />
            <span>OPERATIONAL</span>
          </span>
        );
      case 'DEGRADED':
        return (
          <span className="inline-flex items-center space-x-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-amber-50 text-amber-700 border border-amber-200 shrink-0">
            <AlertTriangle className="w-3 h-3 text-amber-600" />
            <span>DEGRADED</span>
          </span>
        );
      case 'CHECKING':
        return (
          <span className="inline-flex items-center space-x-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-slate-100 text-slate-600 border border-slate-200 shrink-0">
            <RefreshCw className="w-3 h-3 text-slate-500 animate-spin" />
            <span>CHECKING</span>
          </span>
        );
      default:
        return (
          <span className="inline-flex items-center space-x-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-rose-50 text-rose-700 border border-rose-200 shrink-0">
            <XCircle className="w-3 h-3 text-rose-600" />
            <span>OFFLINE</span>
          </span>
        );
    }
  };

  const resolveCardStatus = (componentStatus?: string) => {
    if (componentStatus) return componentStatus;
    return loading && !health ? 'CHECKING' : 'DOWN';
  };

  const db = health?.components?.database;
  const vector = health?.components?.vector_store;
  const storage = health?.components?.storage;
  const llm = health?.components?.llm_provider;
  const overallStatus = computeOverallStatus(health, loading, error);

  const cards = [
    {
      key: 'database',
      title: 'Medical Database',
      subtitle: 'Encrypted Patient Records',
      icon: <Database className="w-4 h-4" />,
      component: db,
      okLabel: 'Connected and Active',
      pendingLabel: 'Verifying...',
    },
    {
      key: 'vector',
      title: 'Evidence Search',
      subtitle: 'Document Retrieval Engine',
      icon: <Cpu className="w-4 h-4" />,
      component: vector,
      okLabel: 'Ready and Indexed',
      pendingLabel: 'Checking...',
    },
    {
      key: 'storage',
      title: 'Document Archive',
      subtitle: 'Medical Document Files',
      icon: <HardDrive className="w-4 h-4" />,
      component: storage,
      okLabel: 'Writable Storage',
      pendingLabel: 'Verifying...',
    },
    {
      key: 'llm',
      title: 'Clinical Assistant',
      subtitle: 'Evidence Synthesis Service',
      icon: <Sparkles className="w-4 h-4" />,
      component: llm,
      okLabel: 'Operational',
      pendingLabel: 'Checking...',
    },
  ];

  return (
    <div className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm mb-8">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-5 border-b border-slate-200 gap-3">
        <div>
          <div className="flex items-center space-x-3">
            <h2 className="text-base font-semibold text-slate-900 tracking-tight">System Service Status</h2>
            {getStatusBadge(overallStatus)}
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Real-time operational availability for medical records, evidence search, document storage, and clinical assistant.
          </p>
        </div>

        <div className="flex items-center space-x-3 text-xs text-slate-500">
          <span>{lastChecked ? `Checked: ${lastChecked.toLocaleTimeString()}` : 'Checking services...'}</span>
          <button
            onClick={fetchHealth}
            disabled={loading}
            className="p-1.5 rounded-lg bg-slate-50 hover:bg-slate-100 text-slate-600 transition-colors border border-slate-200 disabled:opacity-50 cursor-pointer"
            title="Refresh Status"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin text-teal-600' : ''}`} />
          </button>
        </div>
      </div>

      {error ? (
        <div className="mt-5 p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-center space-x-3">
          <XCircle className="w-4 h-4 shrink-0 text-rose-600" />
          <div>
            <p className="font-semibold">Service Notice</p>
            <p className="text-rose-700 mt-0.5">{error} Please check connection or try again shortly.</p>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mt-5">
          {cards.map((card) => {
            const status = resolveCardStatus(card.component?.status);
            const isUp = status === 'UP';
            const footerLabel = card.component
              ? isUp
                ? card.okLabel
                : 'Unavailable'
              : card.pendingLabel;
            return (
              <div key={card.key} className="p-4 rounded-xl bg-slate-50 border border-slate-200 flex flex-col justify-between gap-4">
                <div className="flex flex-col gap-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="p-2 rounded-lg bg-teal-100 text-teal-800 shrink-0">
                      {card.icon}
                    </div>
                    {getStatusBadge(status)}
                  </div>
                  <div>
                    <h3 className="text-sm font-medium text-slate-900">{card.title}</h3>
                    <span className="text-xs text-slate-500">{card.subtitle}</span>
                  </div>
                </div>
                <div className="pt-3 border-t border-slate-200 flex items-center justify-between text-xs text-slate-500">
                  <span className="truncate max-w-[160px]" title={card.component?.message || footerLabel}>
                    {footerLabel}
                  </span>
                  <span className="font-mono text-slate-700 font-medium">
                    {card.component ? `${card.component.latency_ms} ms` : '—'}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
