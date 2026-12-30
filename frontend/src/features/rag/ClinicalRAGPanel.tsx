import React, { useState } from 'react';
import {
  Sparkles,
  Send,
  Loader2,
  AlertCircle,
  CheckCircle2,
  FileText,
  ThumbsUp,
  ThumbsDown,
  Quote,
  Clock,
  HelpCircle,
} from 'lucide-react';
import { CitationItem, RAGQueryResponse } from '../../types';
import { AlertBanner, Button, EmptyState, Modal, Skeleton, useToast } from '../../components/ui';
import { useAuth } from '../auth/AuthContext';
import { PDFCitationViewerModal } from '../documents/PDFCitationViewerModal';
import api from '../../services/api';

interface ClinicalRAGPanelProps {
  patientId: string;
  patientName: string;
}

const PRESET_QUERIES = [
  'What medications are mentioned in the latest discharge summary?',
  'Summarize the laboratory results documented over the last six months.',
  'When was the previous procedure recorded?',
  'Which documents mention the patient\'s reported allergies?',
  'What evidence supports this finding?',
];

export const ClinicalRAGPanel: React.FC<ClinicalRAGPanelProps> = ({
  patientId,
  patientName,
}) => {
  const { token } = useAuth();
  const { showToast } = useToast();
  const [query, setQuery] = useState('');
  const [topK, setTopK] = useState(5);
  const [isLoading, setIsLoading] = useState(false);
  const [response, setResponse] = useState<RAGQueryResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedCitation, setSelectedCitation] = useState<CitationItem | null>(null);
  const [isCitationModalOpen, setIsCitationModalOpen] = useState(false);

  // Feedback state
  const [feedbackSubmitted, setFeedbackSubmitted] = useState<'positive' | 'negative' | null>(null);
  const [isFeedbackOpen, setIsFeedbackOpen] = useState(false);
  const [feedbackRating, setFeedbackRating] = useState<'positive' | 'negative'>('positive');
  const [feedbackComment, setFeedbackComment] = useState('');
  const [feedbackIssue, setFeedbackIssue] = useState('none');
  const [isSubmittingFeedback, setIsSubmittingFeedback] = useState(false);

  const handleSearch = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!query.trim() || !token) return;

    setIsLoading(true);
    setError(null);
    setResponse(null);
    setSelectedCitation(null);
    setFeedbackSubmitted(null);

    try {
      const data = await api.rag.query(query.trim(), patientId, topK);
      setResponse(data);
      if (data.citations.length > 0) {
        setSelectedCitation(data.citations[0]);
      }
    } catch (err: unknown) {
      if (err instanceof Error) {
        setError(err.message);
      } else {
        setError('We could not complete your inquiry. Please try again.');
      }
    } finally {
      setIsLoading(false);
    }
  };

  const submitFeedback = (rating: 'positive' | 'negative') => {
    setFeedbackRating(rating);
    setIsFeedbackOpen(true);
  };

  const handleSendFeedback = async () => {
    if (!response || !token) return;
    setIsSubmittingFeedback(true);
    try {
      await api.rag.submitFeedback({
        patient_id: patientId,
        query: response.query,
        answer: response.answer,
        rating: feedbackRating,
        issue_type: feedbackRating === 'negative' ? feedbackIssue : undefined,
        comment: feedbackComment.trim() || undefined,
      });
      setFeedbackSubmitted(feedbackRating);
      setIsFeedbackOpen(false);
      showToast('Thank you — quality feedback recorded.', 'success');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Could not record feedback.', 'error');
    } finally {
      setIsSubmittingFeedback(false);
    }
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'supported':
        return (
          <span className="px-2 py-0.5 rounded-md text-[10px] font-semibold bg-teal-50 text-teal-800 border border-teal-200">
            Verified Source
          </span>
        );
      case 'partially_supported':
        return (
          <span className="px-2 py-0.5 rounded-md text-[10px] font-semibold bg-amber-50 text-amber-800 border border-amber-200">
            Partially Verified
          </span>
        );
      case 'unsupported':
      default:
        return (
          <span className="px-2 py-0.5 rounded-md text-[10px] font-semibold bg-rose-50 text-rose-800 border border-rose-200">
            Insufficient Evidence
          </span>
        );
    }
  };

  return (
    <div className="rounded-2xl bg-white border border-slate-200 p-6 flex flex-col h-full overflow-hidden shadow-xs text-slate-900">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-slate-100 shrink-0">
        <div>
          <div className="flex items-center space-x-2.5">
            <div className="p-2 rounded-xl bg-teal-50 text-teal-700 border border-teal-200">
              <Sparkles className="w-4 h-4" />
            </div>
            <h2 className="text-sm font-bold text-slate-900">Ask About Medical Records</h2>
            <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-teal-50 text-teal-800 border border-teal-200">
              Page-Anchored
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Patient: <span className="text-teal-800 font-semibold">{patientName}</span> • Answers
            are grounded strictly in verified source records
          </p>
        </div>
      </div>

      {/* Query Form */}
      <form onSubmit={handleSearch} className="mt-4 flex flex-col gap-2.5 shrink-0">
        <div className="flex flex-col sm:flex-row gap-2">
          <label htmlFor="rag-query-input" className="sr-only">
            Ask a clinical question about this patient&apos;s records
          </label>
          <input
            id="rag-query-input"
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask about findings, medications, procedures, or lab results..."
            className="flex-1 min-w-0 px-4 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-slate-900 text-xs placeholder-slate-500 focus:outline-none focus:border-teal-600 focus:bg-white transition-colors"
          />

          <div className="flex gap-2 shrink-0">
            <div className="flex items-center gap-1.5 px-3 py-2 sm:py-0 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-600">
              <label htmlFor="rag-topk-select" className="whitespace-nowrap">Sources:</label>
              <select
                id="rag-topk-select"
                value={topK}
                onChange={(e) => setTopK(parseInt(e.target.value, 10))}
                className="bg-transparent text-slate-900 font-semibold focus:outline-none cursor-pointer"
              >
                <option value="3">Top 3</option>
                <option value="5">Top 5</option>
                <option value="10">Top 10</option>
              </select>
            </div>

            <button
              type="submit"
              disabled={isLoading || !query.trim()}
              className="px-5 py-2.5 rounded-xl bg-teal-700 hover:bg-teal-800 text-white font-semibold text-xs shadow-xs disabled:opacity-50 flex items-center justify-center gap-2 transition-colors cursor-pointer flex-1 sm:flex-none"
            >
              {isLoading ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
                  <span>Searching...</span>
                </>
              ) : (
                <>
                  <Send className="w-4 h-4" aria-hidden="true" />
                  <span>Ask</span>
                </>
              )}
            </button>
          </div>
        </div>

        {/* Suggestion Chips */}
        <div className="flex items-center gap-1.5 flex-wrap pt-1">
          <span className="text-[11px] text-slate-500 font-medium">Suggested questions:</span>
          {PRESET_QUERIES.map((preset) => (
            <button
              key={preset}
              type="button"
              onClick={() => setQuery(preset)}
              className="px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-[11px] transition-colors border border-slate-200 cursor-pointer"
            >
              {preset}
            </button>
          ))}
        </div>
      </form>

      {/* Main Output Container */}
      <div className="mt-4 flex-1 overflow-y-auto space-y-4 pr-1">
        {error && (
          <AlertBanner variant="error" title="Inquiry failed" onDismiss={() => setError(null)}>
            {error}
          </AlertBanner>
        )}

        {isLoading && (
          <div role="status" aria-live="polite" className="p-5 rounded-2xl bg-slate-50 border border-slate-200 space-y-3">
            <div className="flex items-center gap-2 text-xs font-semibold text-teal-800">
              <Loader2 className="w-4 h-4 animate-spin text-teal-700" aria-hidden="true" />
              <span>Searching indexed records and verifying source citations...</span>
            </div>
            <Skeleton className="h-3.5 w-full" />
            <Skeleton className="h-3.5 w-11/12" />
            <Skeleton className="h-3.5 w-3/4" />
          </div>
        )}

        {!response && !isLoading && !error && (
          <EmptyState
            icon={<Sparkles className="w-6 h-6" />}
            title="Medical Records Assistant Ready"
            description="Ask about clinical findings, diagnostic tests, or therapy plans. Every synthesized statement is anchored with direct page numbers from the patient dossier."
          />
        )}

        {response && (
          <div className="space-y-4">
            {/* Abstention Banner if no facts found */}
            {response.retrieval_metadata?.is_abstention ? (
              <div className="p-4 rounded-2xl bg-amber-50 border border-amber-200 text-amber-900 space-y-2">
                <div className="flex items-center space-x-2">
                  <AlertCircle className="w-4 h-4 text-amber-700" />
                  <span className="text-xs font-bold">Insufficient Evidence in Records</span>
                </div>
                <p className="text-xs leading-relaxed">{response.answer}</p>
                <p className="text-[11px] text-amber-800">
                  Patient360 does not generate conclusions not documented in the available medical records.
                </p>
              </div>
            ) : (
              /* Synthesized Answer Card */
              <div className="p-5 rounded-2xl bg-slate-50 border border-slate-200 space-y-3">
                <div className="flex items-center justify-between pb-2 border-b border-slate-200">
                  <div className="flex items-center space-x-2">
                    <CheckCircle2 className="w-4 h-4 text-teal-700" />
                    <span className="text-xs font-bold text-slate-900">Grounded Evidence Summary</span>
                  </div>
                  <div className="flex items-center space-x-2 text-xs">
                    <span className="text-slate-500 text-[11px]">Supporting Evidence:</span>
                    <span className="px-2 py-0.5 rounded-full font-bold bg-teal-50 text-teal-800 text-[11px] border border-teal-200">
                      {response.citations.length} cited source{response.citations.length === 1 ? '' : 's'}
                    </span>
                  </div>
                </div>

                <div className="text-xs text-slate-800 leading-relaxed font-sans whitespace-pre-wrap">
                  {response.answer}
                </div>

                {/* Feedback Bar */}
                <div className="pt-2 border-t border-slate-200 flex items-center justify-between text-[11px] text-slate-500">
                  <div className="flex items-center space-x-3">
                    <span>Helpful answer?</span>
                    <button
                      type="button"
                      onClick={() => submitFeedback('positive')}
                      disabled={feedbackSubmitted !== null}
                      aria-label="Mark answer as helpful"
                      className={`p-1.5 rounded-lg transition-colors cursor-pointer ${
                        feedbackSubmitted === 'positive'
                          ? 'bg-teal-100 text-teal-800'
                          : 'hover:bg-slate-200 text-slate-600 hover:text-teal-700'
                      }`}
                    >
                      <ThumbsUp className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      onClick={() => submitFeedback('negative')}
                      disabled={feedbackSubmitted !== null}
                      aria-label="Mark answer as needing review"
                      className={`p-1.5 rounded-lg transition-colors cursor-pointer ${
                        feedbackSubmitted === 'negative'
                          ? 'bg-rose-100 text-rose-800'
                          : 'hover:bg-slate-200 text-slate-600 hover:text-rose-700'
                      }`}
                    >
                      <ThumbsDown className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                    {feedbackSubmitted && (
                      <span className="text-teal-700 text-[10px] font-semibold">Feedback recorded</span>
                    )}
                  </div>

                  <div className="flex items-center space-x-2 text-slate-400 text-[10px]">
                    <Clock className="w-3 h-3" />
                    <span>Response Time: {response.retrieval_metadata?.total_latency_ms ?? 0}ms</span>
                  </div>
                </div>
              </div>
            )}

            {/* Citations & Evidence Panel */}
            {response.citations.length > 0 && (
              <div className="p-4 rounded-2xl bg-white border border-slate-200 space-y-3 shadow-xs">
                <div className="flex items-center justify-between">
                  <div className="flex items-center space-x-2">
                    <Quote className="w-4 h-4 text-teal-700" />
                    <h3 className="text-xs font-bold text-slate-900">
                      Supporting Document Evidence ({response.citations.length})
                    </h3>
                  </div>
                  <span className="text-[10px] text-slate-500">
                    Click a source below to verify quotation and original PDF page
                  </span>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                  {response.citations.map((c, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => setSelectedCitation(c)}
                      className={`p-3 rounded-xl border text-left transition-all cursor-pointer ${
                        selectedCitation?.exact_quote === c.exact_quote
                          ? 'bg-teal-50 border-teal-300 text-slate-900 shadow-xs'
                          : 'bg-slate-50 border-slate-200 hover:border-slate-300 text-slate-700'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1 mb-1.5">
                        <div className="flex items-center space-x-1.5 overflow-hidden">
                          <FileText className="w-3 h-3 text-teal-700 shrink-0" />
                          <span className="text-xs font-bold truncate text-slate-900">
                            {c.document_title}
                          </span>
                        </div>
                        <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-white border border-slate-200 text-slate-700 shrink-0">
                          Page {c.page_number}
                        </span>
                      </div>

                      <div className="flex items-center justify-between text-[11px]">
                        <span className="text-slate-600 truncate max-w-[180px]">{c.claim_text}</span>
                        {getStatusBadge(c.verification_status)}
                      </div>
                    </button>
                  ))}
                </div>

                {/* Selected Citation Inspector */}
                {selectedCitation && (
                  <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-2 mt-2">
                    <div className="flex items-center justify-between text-xs font-semibold text-slate-800">
                      <span>Source Quotation Verification</span>
                      {getStatusBadge(selectedCitation.verification_status)}
                    </div>
                    <div className="p-3 rounded-lg bg-white font-serif text-xs text-slate-900 leading-relaxed border border-slate-200">
                      &quot;{selectedCitation.exact_quote}&quot;
                    </div>
                    <div className="flex items-center justify-between text-[10px] text-slate-500 pt-1">
                      <div>
                        <span>Document: {selectedCitation.document_title}</span>
                        <span className="mx-1.5">•</span>
                        <span>Page: {selectedCitation.page_number}</span>
                      </div>
                      <button
                        type="button"
                        onClick={() => setIsCitationModalOpen(true)}
                        className="px-3 py-1.5 rounded-lg bg-teal-50 hover:bg-teal-100 text-teal-800 border border-teal-200 text-xs font-semibold flex items-center space-x-1.5 transition-all cursor-pointer shadow-xs"
                      >
                        <FileText className="w-3.5 h-3.5 text-teal-700" />
                        <span>Open Document at Source Page</span>
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* Limitations Notice */}
            {response.limitations.length > 0 && (
              <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 text-[11px] text-slate-600 flex items-start space-x-2">
                <HelpCircle className="w-3.5 h-3.5 text-slate-400 shrink-0 mt-0.5" />
                <div className="space-y-1">
                  <span className="font-semibold text-slate-800">Clinical Notice:</span>
                  {response.limitations.map((lim, i) => (
                    <p key={i}>{lim}</p>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Clinician Feedback Modal */}
      <Modal
        isOpen={isFeedbackOpen}
        onClose={() => setIsFeedbackOpen(false)}
        title={`Submit Quality Rating (${feedbackRating === 'positive' ? 'Helpful' : 'Needs Review'})`}
        subtitle="Provide optional feedback on accuracy or clarity to help improve clinical retrieval."
        maxWidthClass="max-w-md"
        closeLabel="Close feedback dialog"
      >
        <div className="space-y-3">
          {feedbackRating === 'negative' && (
            <div>
              <label htmlFor="rag-feedback-issue" className="text-xs text-slate-700 font-semibold block mb-1">
                Issue Category
              </label>
              <select
                id="rag-feedback-issue"
                value={feedbackIssue}
                onChange={(e) => setFeedbackIssue(e.target.value)}
                className="w-full px-3 py-2 bg-slate-50 border border-slate-200 rounded-xl text-xs text-slate-800 focus:outline-none focus:border-teal-600"
              >
                <option value="none">General Inaccuracy</option>
                <option value="incomplete_evidence">Incomplete Evidence</option>
                <option value="unsupported_claim">Unsupported Claim</option>
                <option value="conflicting_dates">Conflicting Event Dates</option>
              </select>
            </div>
          )}

          <div>
            <label htmlFor="rag-feedback-comment" className="text-xs text-slate-700 font-semibold block mb-1">
              Comments (Optional)
            </label>
            <textarea
              id="rag-feedback-comment"
              value={feedbackComment}
              onChange={(e) => setFeedbackComment(e.target.value)}
              placeholder="Add optional notes for clinical review..."
              rows={3}
              className="w-full p-2.5 bg-slate-50 border border-slate-200 rounded-xl text-xs text-slate-800 focus:outline-none focus:border-teal-600"
            />
          </div>

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-100">
            <Button variant="secondary" onClick={() => setIsFeedbackOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              loading={isSubmittingFeedback}
              onClick={handleSendFeedback}
            >
              {isSubmittingFeedback ? 'Submitting...' : 'Submit Feedback'}
            </Button>
          </div>
        </div>
      </Modal>

      {/* PDF Citation Viewer Modal */}
      {selectedCitation && (
        <PDFCitationViewerModal
          isOpen={isCitationModalOpen}
          onClose={() => setIsCitationModalOpen(false)}
          citation={selectedCitation}
        />
      )}
    </div>
  );
};
