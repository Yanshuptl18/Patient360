import React, { useState, useEffect, useCallback } from 'react';
import {
  Activity,
  Play,
  RotateCcw,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  ShieldAlert,
  Search,
  Loader2,
  BarChart3,
  Cpu,
  Database,
  Lock,
  FlaskConical,
} from 'lucide-react';
import {
  EvaluationRun,
  EvaluationRunSummary,
  EvaluationItemResult,
  AutomatedEvaluationReport,
  CorpusTier,
} from '../../types';
import { useAuth } from '../auth/AuthContext';
import api from '../../services/api';
import { EmptyState } from '../../components/ui';

function fmtPct(value: number | null | undefined): string {
  if (value === null || value === undefined) return 'N/A';
  return `${(value * 100).toFixed(1)}%`;
}

function fmtNum(value: number | null | undefined, digits = 3): string {
  if (value === null || value === undefined) return 'N/A';
  return value.toFixed(digits);
}

export const EvaluationLabPanel: React.FC = () => {
  const { token } = useAuth();
  const [activeCorpusTier, setActiveCorpusTier] = useState<CorpusTier>('synthetic');
  const [autoReports, setAutoReports] = useState<AutomatedEvaluationReport[]>([]);
  const [selectedAutoRunId, setSelectedAutoRunId] = useState<string | null>(null);
  const [isLoadingAutoReports, setIsLoadingAutoReports] = useState(false);

  const [runs, setRuns] = useState<EvaluationRunSummary[]>([]);
  const [currentRun, setCurrentRun] = useState<EvaluationRun | null>(null);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [isRunning, setIsRunning] = useState(false);
  const [isLoadingRuns, setIsLoadingRuns] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Form Controls
  const [retrievalMode, setRetrievalMode] = useState<'hybrid' | 'dense_only' | 'sparse_only'>('hybrid');

  // Filter & Search Controls for Item Results
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedCategoryFilter, setSelectedCategoryFilter] = useState<string>('all');
  const [statusFilter, setStatusFilter] = useState<'all' | 'passed' | 'failed'>('all');
  const [inspectedItem, setInspectedItem] = useState<EvaluationItemResult | null>(null);

  const fetchAutoReports = useCallback(async (tier: CorpusTier) => {
    if (!token) return;
    setIsLoadingAutoReports(true);
    try {
      const data = await api.evaluation.getAutoReports(tier, 20);
      setAutoReports(data);
      setSelectedAutoRunId(data.length > 0 ? data[0].run_id : null);
    } catch (err: unknown) {
      console.error('Failed to load automated evaluation reports:', err);
      setAutoReports([]);
      setSelectedAutoRunId(null);
    } finally {
      setIsLoadingAutoReports(false);
    }
  }, [token]);

  useEffect(() => {
    if (activeCorpusTier !== 'synthetic') {
      fetchAutoReports(activeCorpusTier);
    }
  }, [activeCorpusTier, fetchAutoReports]);

  const activeAutoReport = autoReports.find((r) => r.run_id === selectedAutoRunId) || autoReports[0] || null;

  const fetchRuns = useCallback(async () => {
    if (!token) return;
    setIsLoadingRuns(true);
    try {
      const data = await api.evaluation.getHistory(15);
      setRuns(data);
      if (data.length > 0 && !selectedRunId) {
        setSelectedRunId(data[0].id);
      }
    } catch (err: unknown) {
      console.error('Failed to load evaluation runs:', err);
    } finally {
      setIsLoadingRuns(false);
    }
  }, [token, selectedRunId]);

  const fetchRunDetail = useCallback(
    async (runId: string) => {
      if (!token) return;
      try {
        const data = await api.evaluation.getRun(runId);
        setCurrentRun(data);
      } catch (err: unknown) {
        console.error('Failed to load run detail:', err);
      }
    },
    [token]
  );

  useEffect(() => {
    fetchRuns();
  }, [fetchRuns]);

  useEffect(() => {
    if (selectedRunId) {
      fetchRunDetail(selectedRunId);
    }
  }, [selectedRunId, fetchRunDetail]);

  const handleTriggerRun = async () => {
    if (!token) return;
    setIsRunning(true);
    setError(null);
    try {
      const runData = await api.evaluation.runBenchmark({
        name: `Benchmark Run (${retrievalMode.replace('_', ' ').toUpperCase()})`,
        mode: retrievalMode,
        limit: 50,
      });
      setCurrentRun(runData);
      setSelectedRunId(runData.id);
      fetchRuns();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Benchmark execution failed.');
    } finally {
      setIsRunning(false);
    }
  };

  const filteredItems = (currentRun?.item_results || []).filter((item) => {
    if (selectedCategoryFilter !== 'all' && item.category !== selectedCategoryFilter) {
      return false;
    }
    if (statusFilter === 'passed' && !item.passed) return false;
    if (statusFilter === 'failed' && item.passed) return false;
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      return (
        (item.query || '').toLowerCase().includes(q) ||
        (item.item_id || '').toLowerCase().includes(q) ||
        (item.generated_answer || '').toLowerCase().includes(q)
      );
    }
    return true;
  });

  return (
    <div className="flex flex-col space-y-6">
      {/* Header Banner */}
      <div className="p-6 rounded-2xl bg-white border border-slate-200 shadow-sm relative overflow-hidden">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div>
            <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-full bg-teal-50 border border-teal-200 text-teal-800 text-xs font-semibold mb-2">
              <Activity className="w-3.5 h-3.5 text-teal-700" />
              <span>Clinical Evidence Quality Lab</span>
            </div>
            <h2 className="text-xl font-bold text-slate-900 tracking-tight">
              Clinical Accuracy &amp; Evidence Verification Laboratory
            </h2>
            <p className="text-xs text-slate-600 mt-1 max-w-2xl leading-relaxed">
              Synthetic clinical benchmark evaluating Evidence Retrieval (Recall@5, MRR), Faithfulness, Citation Precision, and Patient-Scoped Abstention across 16 clinical challenge categories. Offline runs use <span className="font-semibold text-slate-800">MockLLMProvider</span> and are kept separate from live Gemini cloud performance.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <label htmlFor="eval-retrieval-mode" className="sr-only">
              Select retrieval evaluation mode
            </label>
            <select
              id="eval-retrieval-mode"
              value={retrievalMode}
              onChange={(e) => setRetrievalMode(e.target.value as 'hybrid' | 'dense_only' | 'sparse_only')}
              className="px-3 py-2 rounded-xl bg-white border border-slate-300 text-xs text-slate-700 font-medium focus:outline-none focus:border-teal-600 shadow-xs"
            >
              <option value="hybrid">Mode: Hybrid (Dense + BM25 + RRF)</option>
              <option value="dense_only">Mode: Semantic-Only Search</option>
              <option value="sparse_only">Mode: Keyword-Only Search (BM25)</option>
            </select>

            <button
              type="button"
              onClick={handleTriggerRun}
              disabled={isRunning}
              className="px-4 py-2 rounded-xl bg-teal-700 hover:bg-teal-800 text-white font-semibold text-xs flex items-center gap-2 transition-colors shadow-xs disabled:opacity-50 cursor-pointer"
            >
              {isRunning ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
                  <span>Evaluating Cases...</span>
                </>
              ) : (
                <>
                  <Play className="w-3.5 h-3.5 fill-current" aria-hidden="true" />
                  <span>Run Quality Assessment</span>
                </>
              )}
            </button>

            <button
              type="button"
              onClick={fetchRuns}
              disabled={isLoadingRuns}
              aria-label="Refresh evaluation history"
              className="p-2 rounded-xl bg-slate-50 hover:bg-slate-100 text-slate-600 border border-slate-200 transition-colors cursor-pointer"
              title="Refresh Historical Runs"
            >
              <RotateCcw className={`w-3.5 h-3.5 ${isLoadingRuns ? 'animate-spin' : ''}`} aria-hidden="true" />
            </button>
          </div>
        </div>

        {error && (
          <div className="mt-4 p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-center space-x-2">
            <ShieldAlert className="w-4 h-4 shrink-0 text-rose-600" />
            <span>{error}</span>
          </div>
        )}
      </div>

      {/* Corpus Tier Separation Tabs */}
      <div
        role="tablist"
        aria-label="Evaluation corpus tier"
        className="flex flex-wrap gap-2 p-1.5 rounded-2xl bg-slate-100 border border-slate-200 w-fit"
      >
        <button
          type="button"
          role="tab"
          aria-selected={activeCorpusTier === 'synthetic'}
          onClick={() => setActiveCorpusTier('synthetic')}
          className={`px-3.5 py-2 rounded-xl text-xs font-semibold flex items-center gap-2 transition-colors cursor-pointer ${
            activeCorpusTier === 'synthetic'
              ? 'bg-white text-teal-800 shadow-xs border border-slate-200'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          <FlaskConical className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Synthetic Benchmark</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeCorpusTier === 'public_research'}
          onClick={() => setActiveCorpusTier('public_research')}
          className={`px-3.5 py-2 rounded-xl text-xs font-semibold flex items-center gap-2 transition-colors cursor-pointer ${
            activeCorpusTier === 'public_research'
              ? 'bg-white text-teal-800 shadow-xs border border-slate-200'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          <Database className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Public Real-World Research</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeCorpusTier === 'private_clinical'}
          onClick={() => setActiveCorpusTier('private_clinical')}
          className={`px-3.5 py-2 rounded-xl text-xs font-semibold flex items-center gap-2 transition-colors cursor-pointer ${
            activeCorpusTier === 'private_clinical'
              ? 'bg-white text-teal-800 shadow-xs border border-slate-200'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          <Lock className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Private Clinical</span>
        </button>
      </div>

      {/* Real-World Public & Private Corpus Automated Evaluation Views */}
      {activeCorpusTier !== 'synthetic' && (
        <section className="space-y-4">
          {isLoadingAutoReports ? (
            <div className="p-10 rounded-2xl bg-white border border-slate-200 flex items-center justify-center gap-2 text-xs text-slate-600">
              <Loader2 className="w-4 h-4 animate-spin text-teal-700" aria-hidden="true" />
              <span>Loading persisted evaluation reports...</span>
            </div>
          ) : !activeAutoReport ? (
            <div className="rounded-2xl bg-white border border-slate-200 p-6">
              <EmptyState
                icon={
                  activeCorpusTier === 'private_clinical' ? (
                    <Lock className="w-6 h-6" aria-hidden="true" />
                  ) : (
                    <Database className="w-6 h-6" aria-hidden="true" />
                  )
                }
                title={
                  activeCorpusTier === 'private_clinical'
                    ? 'Private Clinical Corpus Not Configured'
                    : 'No Public Research Evaluation Reports Yet'
                }
                description={
                  activeCorpusTier === 'private_clinical'
                    ? 'Authorized private clinical corpora are isolated and never bundled or sent to external LLM APIs. Configure a legally approved local corpus before running private evaluations.'
                    : 'Run `python -m backend.evaluation.run --corpus public_research --mode all --use-real-embeddings` to generate a leakage-controlled report against verified CC-BY PubMed Central Open Access articles.'
                }
              />
            </div>
          ) : (
            <div className="space-y-4">
              {/* Disclaimer & Run Metadata */}
              <div className="p-5 rounded-2xl bg-white border border-slate-200 shadow-xs space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-teal-50 border border-teal-200 text-teal-800 text-[11px] font-semibold">
                      <span>{activeAutoReport.corpus_tier === 'public_research' ? 'Public Open-Access Corpus (CC-BY / CC0)' : 'Private Clinical Corpus'}</span>
                    </div>
                    <h3 className="text-base font-bold text-slate-900 mt-1.5">{activeAutoReport.dataset_name}</h3>
                    <p className="text-[11px] text-slate-500 font-mono mt-0.5">
                      Run: {activeAutoReport.run_id} • Version: {activeAutoReport.dataset_version} • Hash: {activeAutoReport.corpus_hash.slice(0, 12)} • Commit: {activeAutoReport.git_commit}
                    </p>
                  </div>
                  <div className="text-right text-[11px] text-slate-500">
                    <div>{new Date(activeAutoReport.timestamp).toLocaleString()}</div>
                    <div className="font-mono text-slate-700 mt-0.5">{activeAutoReport.embedding_model}</div>
                  </div>
                </div>

                {autoReports.length > 1 && (
                  <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100">
                    <span className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider">Compare Versions:</span>
                    {autoReports.map((rep) => (
                      <button
                        key={rep.run_id}
                        type="button"
                        onClick={() => setSelectedAutoRunId(rep.run_id)}
                        className={`px-2.5 py-1 rounded-lg border text-[11px] font-mono cursor-pointer ${
                          activeAutoReport.run_id === rep.run_id
                            ? 'bg-teal-50 border-teal-500 text-teal-800 font-semibold'
                            : 'bg-slate-50 border-slate-200 text-slate-600 hover:bg-slate-100'
                        }`}
                      >
                        {rep.dataset_version}
                      </button>
                    ))}
                  </div>
                )}

                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 pt-2">
                  <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                    <div className="text-[10px] text-slate-500">Held-Out Docs</div>
                    <div className="text-lg font-bold text-slate-900">{activeAutoReport.document_count}</div>
                  </div>
                  <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                    <div className="text-[10px] text-slate-500">Chunks Indexed</div>
                    <div className="text-lg font-bold text-slate-900">{activeAutoReport.chunk_count}</div>
                  </div>
                  <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                    <div className="text-[10px] text-slate-500">Generated Cases</div>
                    <div className="text-lg font-bold text-slate-900">{activeAutoReport.generation_stats.final_cases}</div>
                  </div>
                  <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                    <div className="text-[10px] text-slate-500">Rejected / Dedup</div>
                    <div className="text-lg font-bold text-slate-900">
                      {activeAutoReport.generation_stats.rejected_validation + activeAutoReport.generation_stats.duplicates_removed}
                    </div>
                  </div>
                  <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                    <div className="text-[10px] text-slate-500">Cross-Split Overlap</div>
                    <div className="text-lg font-bold text-emerald-700">
                      {activeAutoReport.leakage_audit.cross_split_doc_overlap}
                    </div>
                  </div>
                  <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                    <div className="text-[10px] text-slate-500">Split / Seed</div>
                    <div className="text-sm font-bold text-slate-800 mt-1 font-mono">
                      {activeAutoReport.split_evaluated} / {activeAutoReport.random_seed}
                    </div>
                  </div>
                </div>
              </div>

              {/* Automated Mode Comparison Table */}
              <div className="p-5 rounded-2xl bg-white border border-slate-200 shadow-xs overflow-x-auto">
                <h4 className="text-sm font-semibold text-slate-900 mb-3">Retrieval, Quality &amp; Latency Comparison</h4>
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="bg-slate-50 text-[11px] text-slate-600 font-semibold border-b border-slate-200">
                    <tr>
                      <th className="py-2.5 px-3">Mode</th>
                      <th className="py-2.5 px-2 text-right">R@1</th>
                      <th className="py-2.5 px-2 text-right">R@5</th>
                      <th className="py-2.5 px-2 text-right">R@10</th>
                      <th className="py-2.5 px-2 text-right">P@5</th>
                      <th className="py-2.5 px-2 text-right">MRR</th>
                      <th className="py-2.5 px-2 text-right">nDCG@10</th>
                      <th className="py-2.5 px-2 text-right">Faithfulness</th>
                      <th className="py-2.5 px-2 text-right">Relevance</th>
                      <th className="py-2.5 px-2 text-right">Cit. Prec</th>
                      <th className="py-2.5 px-2 text-right">Ret P50 / P95</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {activeAutoReport.modes.map((m) => (
                      <tr key={m.mode} className="hover:bg-slate-50">
                        <td className="py-2.5 px-3 font-mono font-semibold text-teal-800">{m.mode}</td>
                        <td className="py-2.5 px-2 text-right font-mono">{fmtPct(m.retrieval.recall_at_1.value)}</td>
                        <td className="py-2.5 px-2 text-right font-mono font-semibold">{fmtPct(m.retrieval.recall_at_5.value)}</td>
                        <td className="py-2.5 px-2 text-right font-mono">{fmtPct(m.retrieval.recall_at_10.value)}</td>
                        <td className="py-2.5 px-2 text-right font-mono">{fmtPct(m.retrieval.precision_at_5.value)}</td>
                        <td className="py-2.5 px-2 text-right font-mono">{fmtNum(m.retrieval.mrr.value)}</td>
                        <td className="py-2.5 px-2 text-right font-mono">{fmtNum(m.retrieval.ndcg_at_10.value)}</td>
                        <td className="py-2.5 px-2 text-right font-mono">{fmtPct(m.answer_quality.faithfulness)}</td>
                        <td className="py-2.5 px-2 text-right font-mono">{fmtPct(m.answer_quality.relevance)}</td>
                        <td className="py-2.5 px-2 text-right font-mono">{fmtPct(m.answer_quality.citation_precision)}</td>
                        <td className="py-2.5 px-2 text-right font-mono text-slate-600">
                          {m.latency_ms.retrieval_p50.toFixed(1)} / {m.latency_ms.retrieval_p95.toFixed(1)} ms
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>

                <div className="mt-4 grid grid-cols-1 md:grid-cols-3 gap-3">
                  {activeAutoReport.modes.map((m) => (
                    <div key={`abst-${m.mode}`} className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 text-[11px] space-y-1">
                      <div className="font-semibold text-slate-900">Abstention — <span className="font-mono text-teal-800">{m.mode}</span></div>
                      <div className="text-slate-600">
                        Precision: <strong className="text-slate-900">{fmtPct(m.abstention.abstention_precision)}</strong> • Recall: <strong className="text-slate-900">{fmtPct(m.abstention.abstention_recall)}</strong>
                      </div>
                      <div className="text-slate-600">
                        False Answer: <strong className="text-slate-900">{fmtPct(m.abstention.false_answer_rate)}</strong> • Coverage: <strong className="text-slate-900">{fmtPct(m.abstention.answerable_query_coverage)}</strong>
                      </div>
                      <div className="text-[10px] text-slate-500">
                        TA={m.abstention.true_abstentions}, FA={m.abstention.false_answers}, FAbs={m.abstention.false_abstentions}, TAns={m.abstention.true_answers}
                      </div>
                    </div>
                  ))}
                </div>

                <p className="mt-3 text-[11px] text-slate-500">
                  <strong>Methodology note:</strong> Automated questions are derived from verified source metadata and factual section sentences (zero manual labeling) with document-level splitting. These metrics measure retrieval and grounding behavior only — they are <strong>not</strong> clinical validation or regulatory certification.
                </p>
              </div>
            </div>
          )}
        </section>
      )}

      {/* Historical Run Selector Strip (Synthetic Benchmark) */}
      {activeCorpusTier === 'synthetic' && runs.length > 0 && (
        <div className="flex items-center space-x-2 overflow-x-auto pb-1 text-xs">
          <span className="text-slate-500 text-[11px] font-semibold shrink-0 uppercase tracking-wider">
            Execution History:
          </span>
          {runs.map((r) => (
            <button
              key={r.id}
              onClick={() => setSelectedRunId(r.id)}
              className={`px-3 py-1.5 rounded-xl border shrink-0 transition-all text-left flex items-center space-x-2 cursor-pointer ${
                selectedRunId === r.id
                  ? 'bg-teal-50 border-teal-500 text-teal-800 font-semibold shadow-xs'
                  : 'bg-white border-slate-200 text-slate-600 hover:text-slate-900 hover:border-slate-300'
              }`}
            >
              <span>{r.name}</span>
              <span className="text-[10px] px-1.5 py-0.5 rounded-md bg-slate-100 text-slate-600 uppercase font-medium">
                {r.mode}
              </span>
              <span className={`text-[10px] font-bold ${r.passed_items === r.total_items ? 'text-emerald-700' : 'text-amber-700'}`}>
                {r.passed_items}/{r.total_items}
              </span>
            </button>
          ))}
        </div>
      )}

      {/* Primary Target Metrics Scorecard */}
      {activeCorpusTier === 'synthetic' && currentRun && (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-7 gap-3">
          <div className="p-4 rounded-xl bg-white border border-slate-200 shadow-xs">
            <div className="flex items-center justify-between text-slate-500 text-[11px] mb-1">
              <span className="font-medium">Recall@5</span>
              <span className="text-[10px] text-slate-400">Target ≥ 0.85</span>
            </div>
            <div className="text-xl font-bold text-slate-900 flex items-center space-x-1.5">
              <span>{(currentRun.recall_at_5 * 100).toFixed(1)}%</span>
              {currentRun.recall_at_5 >= 0.85 ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-600" />
              ) : (
                <XCircle className="w-4 h-4 text-rose-600" />
              )}
            </div>
            <div className="text-[10px] text-emerald-700 mt-1 font-medium">Top 5 Hit Rate</div>
          </div>

          <div className="p-4 rounded-xl bg-white border border-slate-200 shadow-xs">
            <div className="flex items-center justify-between text-slate-500 text-[11px] mb-1">
              <span className="font-medium">MRR</span>
              <span className="text-[10px] text-slate-400">Target ≥ 0.75</span>
            </div>
            <div className="text-xl font-bold text-slate-900 flex items-center space-x-1.5">
              <span>{currentRun.mrr.toFixed(3)}</span>
              {currentRun.mrr >= 0.75 ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-600" />
              ) : (
                <XCircle className="w-4 h-4 text-rose-600" />
              )}
            </div>
            <div className="text-[10px] text-teal-700 mt-1 font-medium">Reciprocal Rank</div>
          </div>

          <div className="p-4 rounded-xl bg-white border border-slate-200 shadow-xs">
            <div className="flex items-center justify-between text-slate-500 text-[11px] mb-1">
              <span className="font-medium">Faithfulness</span>
              <span className="text-[10px] text-slate-400">Target ≥ 0.85</span>
            </div>
            <div className="text-xl font-bold text-slate-900 flex items-center space-x-1.5">
              <span>{(currentRun.faithfulness * 100).toFixed(1)}%</span>
              {currentRun.faithfulness >= 0.85 ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-600" />
              ) : (
                <XCircle className="w-4 h-4 text-rose-600" />
              )}
            </div>
            <div className="text-[10px] text-sky-700 mt-1 font-medium">Grounded Entailment</div>
          </div>

          <div className="p-4 rounded-xl bg-white border border-slate-200 shadow-xs">
            <div className="flex items-center justify-between text-slate-500 text-[11px] mb-1">
              <span className="font-medium">Precision</span>
              <span className="text-[10px] text-slate-400">Target ≥ 0.90</span>
            </div>
            <div className="text-xl font-bold text-slate-900 flex items-center space-x-1.5">
              <span>{(currentRun.citation_precision * 100).toFixed(1)}%</span>
              {currentRun.citation_precision >= 0.90 ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-600" />
              ) : (
                <XCircle className="w-4 h-4 text-rose-600" />
              )}
            </div>
            <div className="text-[10px] text-indigo-700 mt-1 font-medium">Citation Provenance</div>
          </div>

          <div className="p-4 rounded-xl bg-white border border-slate-200 shadow-xs">
            <div className="flex items-center justify-between text-slate-500 text-[11px] mb-1">
              <span className="font-medium">Abstention</span>
              <span className="text-[10px] text-slate-400">Target 100%</span>
            </div>
            <div className="text-xl font-bold text-slate-900 flex items-center space-x-1.5">
              <span>{(currentRun.abstention_accuracy * 100).toFixed(1)}%</span>
              {currentRun.abstention_accuracy >= 0.99 ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-600" />
              ) : (
                <XCircle className="w-4 h-4 text-rose-600" />
              )}
            </div>
            <div className="text-[10px] text-amber-700 mt-1 font-medium">Zero Hallucinations</div>
          </div>

          <div className="p-4 rounded-xl bg-white border border-slate-200 shadow-xs">
            <div className="flex items-center justify-between text-slate-500 text-[11px] mb-1">
              <span className="font-medium">Ret P95</span>
              <span className="text-[10px] text-slate-400">Target ≤ 1.5s</span>
            </div>
            <div className="text-xl font-bold text-slate-900 flex items-center space-x-1.5">
              <span>{currentRun.p95_retrieval_latency_ms.toFixed(0)} ms</span>
              {currentRun.p95_retrieval_latency_ms <= 1500 ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-600" />
              ) : (
                <XCircle className="w-4 h-4 text-rose-600" />
              )}
            </div>
            <div className="text-[10px] text-slate-500 mt-1 font-medium">Retrieval Latency</div>
          </div>

          <div className="p-4 rounded-xl bg-white border border-slate-200 shadow-xs">
            <div className="flex items-center justify-between text-slate-500 text-[11px] mb-1">
              <span className="font-medium">E2E P95</span>
              <span className="text-[10px] text-slate-400">Target ≤ 4.0s</span>
            </div>
            <div className="text-xl font-bold text-slate-900 flex items-center space-x-1.5">
              <span>{currentRun.p95_e2e_latency_ms.toFixed(0)} ms</span>
              {currentRun.p95_e2e_latency_ms <= 4000 ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-600" />
              ) : (
                <XCircle className="w-4 h-4 text-rose-600" />
              )}
            </div>
            <div className="text-[10px] text-slate-500 mt-1 font-medium">End-to-End Latency</div>
          </div>
        </div>
      )}

      {/* Category Performance Breakdown Grid */}
      {activeCorpusTier === 'synthetic' && currentRun && currentRun.summary_metrics?.categories && (
        <section>
          <div className="flex items-center space-x-2 mb-3">
            <BarChart3 className="w-4 h-4 text-teal-700" />
            <h3 className="text-sm font-semibold text-slate-900">Category Performance Breakdown</h3>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {Object.entries(currentRun.summary_metrics.categories).map(([catKey, cat]) => (
              <div
                key={catKey}
                className="p-4 rounded-xl bg-white border border-slate-200 shadow-xs hover:border-slate-300 transition-colors"
              >
                <div className="flex items-center justify-between mb-2">
                  <span className="text-xs font-semibold text-slate-900">{cat.category_label}</span>
                  <span className="text-[11px] font-mono px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 border border-slate-200">
                    {cat.passed_items} / {cat.total_items} Passed
                  </span>
                </div>

                {/* Progress Bar */}
                <div className="w-full bg-slate-100 rounded-full h-1.5 mb-3 overflow-hidden border border-slate-200">
                  <div
                    className="bg-teal-600 h-1.5 rounded-full transition-all"
                    style={{ width: `${cat.pass_rate * 100}%` }}
                  />
                </div>

                <div className="grid grid-cols-3 gap-2 text-center text-[10px] text-slate-500 pt-1 border-t border-slate-100">
                  <div>
                    <div className="text-slate-400">Pass Rate</div>
                    <div className="font-semibold text-slate-800 mt-0.5">{(cat.pass_rate * 100).toFixed(0)}%</div>
                  </div>
                  <div>
                    <div className="text-slate-400">Faithfulness</div>
                    <div className="font-semibold text-teal-700 mt-0.5">{(cat.avg_faithfulness * 100).toFixed(0)}%</div>
                  </div>
                  <div>
                    <div className="text-slate-400">Citation Prec</div>
                    <div className="font-semibold text-sky-700 mt-0.5">{(cat.avg_citation_precision * 100).toFixed(0)}%</div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Controlled Retrieval Experiment Comparison Bar */}
      {activeCorpusTier === 'synthetic' && (
      <section className="p-5 rounded-2xl bg-slate-50 border border-slate-200 shadow-xs">
        <div className="flex items-center space-x-2 mb-1.5">
          <Cpu className="w-4 h-4 text-teal-700" />
          <h3 className="text-xs font-bold text-slate-900 uppercase tracking-wider">
            Clinical Retrieval Accuracy Comparison Across Search Methods
          </h3>
        </div>
        <p className="text-xs text-slate-600 mb-4 leading-relaxed">
          Measured on the 150-item offline synthetic benchmark (126 answerable queries, shared 163-chunk distractor pool, real FastEmbed ONNX embeddings):
        </p>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
          <div className="p-4 rounded-xl bg-white border border-teal-500/40 shadow-xs">
            <div className="text-teal-800 font-semibold mb-1">Hybrid (Dense + BM25 + RRF)</div>
            <p className="text-[11px] text-slate-600">Blends contextual semantic vectors with exact medical terminology via RRF (k=60).</p>
            <div className="mt-2 text-slate-800 font-mono text-[11px] font-medium">R@5: 98.41% • R@1: 91.27% • MRR: 0.943</div>
            <div className="text-[10px] text-emerald-700 mt-0.5 font-semibold">Recommended Production Standard</div>
          </div>

          <div className="p-4 rounded-xl bg-white border border-slate-200 shadow-xs">
            <div className="text-slate-800 font-semibold mb-1">Semantic-Only (FastEmbed ONNX)</div>
            <p className="text-[11px] text-slate-600">Understands medical synonyms and broader disease concepts.</p>
            <div className="mt-2 text-slate-700 font-mono text-[11px]">R@5: 99.21% • R@1: 91.27% • MRR: 0.947</div>
            <div className="text-[10px] text-amber-700 mt-0.5 font-semibold">Strong semantic recall; weaker exact code guarantee</div>
          </div>

          <div className="p-4 rounded-xl bg-white border border-slate-200 shadow-xs">
            <div className="text-slate-800 font-semibold mb-1">Keyword-Only (Clinical BM25)</div>
            <p className="text-[11px] text-slate-600">Exact clinical token matching across document chunks.</p>
            <div className="mt-2 text-slate-700 font-mono text-[11px]">R@5: 93.65% • R@1: 75.40% • MRR: 0.832</div>
            <div className="text-[10px] text-amber-700 mt-0.5 font-semibold">Fast lexical lookup; misses synonyms</div>
          </div>
        </div>
      </section>
      )}

      {/* 50-Item Results Explorer */}
      {activeCorpusTier === 'synthetic' && (
      <section className="flex flex-col bg-white rounded-2xl border border-slate-200 p-5 shadow-xs">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">Benchmark Item Execution Log</h3>
            <p className="text-xs text-slate-500">
              Showing {filteredItems.length} of {currentRun?.item_results?.length || 0} evaluated test queries
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                aria-label="Filter benchmark queries"
                placeholder="Filter queries..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="pl-8 pr-3 py-1.5 rounded-xl bg-slate-50 border border-slate-300 text-xs text-slate-800 placeholder-slate-400 focus:outline-none focus:border-teal-500 w-44"
              />
            </div>

            <select
              aria-label="Filter benchmark items by category"
              value={selectedCategoryFilter}
              onChange={(e) => setSelectedCategoryFilter(e.target.value)}
              className="px-2.5 py-1.5 rounded-xl bg-slate-50 border border-slate-300 text-xs text-slate-700 focus:outline-none focus:border-teal-500"
            >
              <option value="all">All Categories</option>
              <option value="single_doc_factual">Single-Doc Factual</option>
              <option value="multi_doc_longitudinal">Multi-Doc Longitudinal</option>
              <option value="contradictory_records">Contradictory Records</option>
              <option value="unanswerable_abstention">Unanswerable / Abstention</option>
              <option value="adversarial_injection">Adversarial Injection</option>
              <option value="research_matrix">Research Matrix</option>
            </select>

            <select
              aria-label="Filter benchmark items by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as 'all' | 'passed' | 'failed')}
              className="px-2.5 py-1.5 rounded-xl bg-slate-50 border border-slate-300 text-xs text-slate-700 focus:outline-none focus:border-teal-500"
            >
              <option value="all">All Statuses</option>
              <option value="passed">Passed Only</option>
              <option value="failed">Failed Only</option>
            </select>
          </div>
        </div>

        {/* Results Table */}
        <div className="overflow-x-auto rounded-xl border border-slate-200">
          <table className="w-full text-left border-collapse text-xs">
            <thead className="bg-slate-50 sticky top-0 text-[11px] text-slate-600 font-semibold border-b border-slate-200">
              <tr>
                <th className="py-2.5 px-3">Item ID</th>
                <th className="py-2.5 px-3">Category</th>
                <th className="py-2.5 px-3">Clinical Query</th>
                <th className="py-2.5 px-3 text-center">Hit@5</th>
                <th className="py-2.5 px-3 text-center">MRR</th>
                <th className="py-2.5 px-3 text-center">Faithfulness</th>
                <th className="py-2.5 px-3 text-center">Status</th>
                <th className="py-2.5 px-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 font-sans text-slate-700">
              {filteredItems.map((item) => (
                <tr key={item.item_id} className="hover:bg-slate-50/80 transition-colors">
                  <td className="py-2.5 px-3 font-mono text-[11px] text-teal-700 font-medium">{item.item_id}</td>
                  <td className="py-2.5 px-3 text-[11px] text-slate-600">
                    <span className="px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 border border-slate-200">
                      {item.category.replace('_', ' ')}
                    </span>
                  </td>
                  <td className="py-2.5 px-3 text-slate-800 max-w-sm truncate" title={item.query}>
                    {item.query}
                  </td>
                  <td className="py-2.5 px-3 text-center">
                    {item.hit_at_5 ? (
                      <span className="text-emerald-700 font-bold">1</span>
                    ) : (
                      <span className="text-rose-700 font-bold">0</span>
                    )}
                  </td>
                  <td className="py-2.5 px-3 text-center font-mono text-[11px] text-slate-700">
                    {item.reciprocal_rank.toFixed(2)}
                  </td>
                  <td className="py-2.5 px-3 text-center font-mono text-[11px] text-teal-700 font-medium">
                    {(item.faithfulness_score * 100).toFixed(0)}%
                  </td>
                  <td className="py-2.5 px-3 text-center">
                    {item.passed ? (
                      <span className="inline-flex items-center space-x-1 px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 text-[10px] font-semibold border border-emerald-200">
                        <CheckCircle2 className="w-3 h-3" />
                        <span>PASS</span>
                      </span>
                    ) : (
                      <span className="inline-flex items-center space-x-1 px-2 py-0.5 rounded-full bg-rose-50 text-rose-700 text-[10px] font-semibold border border-rose-200">
                        <XCircle className="w-3 h-3" />
                        <span>FAIL</span>
                      </span>
                    )}
                  </td>
                  <td className="py-2.5 px-3 text-right">
                    <button
                      onClick={() => setInspectedItem(item)}
                      className="px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-[11px] font-medium transition-colors cursor-pointer"
                    >
                      Inspect
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      )}

      {/* Inspect Item Modal */}
      {inspectedItem && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white border border-slate-200 rounded-2xl max-w-2xl w-full p-6 shadow-xl relative max-h-[85vh] overflow-y-auto">
            <div className="flex items-center justify-between pb-3 border-b border-slate-200 mb-4">
              <div className="flex items-center space-x-2">
                <span className="text-xs font-mono px-2 py-0.5 rounded-md bg-teal-50 text-teal-800 border border-teal-200 font-semibold">
                  {inspectedItem.item_id}
                </span>
                <span className="text-xs text-slate-500 uppercase tracking-wider font-semibold">
                  {inspectedItem.category.replace('_', ' ')}
                </span>
              </div>
              <button
                onClick={() => setInspectedItem(null)}
                className="p-1 rounded-lg hover:bg-slate-100 text-slate-400 hover:text-slate-700 cursor-pointer"
              >
                ✕
              </button>
            </div>

            <div className="space-y-4 text-xs">
              <div>
                <label className="text-slate-700 font-semibold block mb-1">Clinical Benchmark Query</label>
                <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-slate-800 font-medium">
                  {inspectedItem.query}
                </div>
              </div>

              <div>
                <label className="text-slate-700 font-semibold block mb-1">Synthesized Grounded Response</label>
                <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-slate-700 leading-relaxed font-sans">
                  {inspectedItem.generated_answer}
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-2">
                <div className="p-2.5 rounded-xl bg-slate-50 border border-slate-200 text-center">
                  <div className="text-[10px] text-slate-500">Hit@5</div>
                  <div className="text-sm font-bold text-slate-900 mt-0.5">
                    {inspectedItem.hit_at_5 ? 'Yes' : 'No'}
                  </div>
                </div>
                <div className="p-2.5 rounded-xl bg-slate-50 border border-slate-200 text-center">
                  <div className="text-[10px] text-slate-500">Reciprocal Rank</div>
                  <div className="text-sm font-bold text-teal-700 mt-0.5">
                    {inspectedItem.reciprocal_rank.toFixed(3)}
                  </div>
                </div>
                <div className="p-2.5 rounded-xl bg-slate-50 border border-slate-200 text-center">
                  <div className="text-[10px] text-slate-500">Faithfulness</div>
                  <div className="text-sm font-bold text-sky-700 mt-0.5">
                    {(inspectedItem.faithfulness_score * 100).toFixed(0)}%
                  </div>
                </div>
                <div className="p-2.5 rounded-xl bg-slate-50 border border-slate-200 text-center">
                  <div className="text-[10px] text-slate-500">Citation Prec</div>
                  <div className="text-sm font-bold text-indigo-700 mt-0.5">
                    {(inspectedItem.citation_precision_score * 100).toFixed(0)}%
                  </div>
                </div>
              </div>

              {inspectedItem.failure_reason && (
                <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 flex items-center space-x-2">
                  <AlertTriangle className="w-4 h-4 shrink-0 text-rose-600" />
                  <span>Failure Reason: {inspectedItem.failure_reason}</span>
                </div>
              )}
            </div>

            <div className="mt-6 flex justify-end">
              <button
                onClick={() => setInspectedItem(null)}
                className="px-4 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold cursor-pointer"
              >
                Close Inspector
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
