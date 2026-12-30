import React, { useState } from 'react';
import {
  FileText,
  Upload,
  Download,
  Trash2,
  Clock,
  CheckCircle2,
  Filter,
  Eye,
  Loader2,
  Search,
  Check,
  AlertTriangle,
  XCircle,
} from 'lucide-react';
import { Document, DocType } from '../../types';
import { useAuth } from '../auth/AuthContext';
import { AlertBanner, ConfirmDialog, EmptyState, useToast } from '../../components/ui';
import api from '../../services/api';
import { DocumentUploadModal } from './DocumentUploadModal';
import { ChunkInspectorModal } from './ChunkInspectorModal';
import { SemanticSearchModal } from './SemanticSearchModal';

interface DocumentListProps {
  patientId: string;
  patientName: string;
  documents: Document[];
  onRefresh: () => void;
}

const DOC_TYPE_LABELS: Record<DocType, { label: string; color: string }> = {
  patient_record: { label: 'Patient Record', color: 'bg-teal-50 text-teal-800 border-teal-200' },
  lab_report: { label: 'Lab Report', color: 'bg-blue-50 text-blue-800 border-blue-200' },
  discharge_summary: { label: 'Discharge Summary', color: 'bg-amber-50 text-amber-800 border-amber-200' },
  research_paper: { label: 'Research Paper', color: 'bg-indigo-50 text-indigo-800 border-indigo-200' },
  clinical_guideline: { label: 'Clinical Guideline', color: 'bg-purple-50 text-purple-800 border-purple-200' },
};

const renderIngestionStatus = (status: Document['ingestion_status']) => {
  switch (status) {
    case 'completed':
      return (
        <span className="text-emerald-800 font-medium inline-flex items-center gap-1">
          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" aria-hidden="true" />
          <span>Indexed &amp; Ready</span>
        </span>
      );
    case 'processing':
      return (
        <span className="text-teal-800 font-medium inline-flex items-center gap-1">
          <Loader2 className="w-3.5 h-3.5 text-teal-700 animate-spin" aria-hidden="true" />
          <span>Processing</span>
        </span>
      );
    case 'failed':
      return (
        <span className="text-rose-800 font-medium inline-flex items-center gap-1">
          <XCircle className="w-3.5 h-3.5 text-rose-600" aria-hidden="true" />
          <span>Processing Failed</span>
        </span>
      );
    case 'pending':
    default:
      return (
        <span className="text-amber-800 font-medium inline-flex items-center gap-1">
          <Clock className="w-3.5 h-3.5 text-amber-600" aria-hidden="true" />
          <span>Uploaded — Pending Processing</span>
        </span>
      );
  }
};

export const DocumentList: React.FC<DocumentListProps> = ({
  patientId,
  patientName,
  documents,
  onRefresh,
}) => {
  const { user } = useAuth();
  const { showToast } = useToast();
  const [isUploadOpen, setIsUploadOpen] = useState(false);
  const [filterType, setFilterType] = useState<string>('all');
  const [isDeletingId, setIsDeletingId] = useState<string | null>(null);
  const [docPendingDelete, setDocPendingDelete] = useState<Document | null>(null);
  const [inspectingDocument, setInspectingDocument] = useState<Document | null>(null);
  const [isIngestingId, setIsIngestingId] = useState<string | null>(null);
  const [isSearchOpen, setIsSearchOpen] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const handleIngest = async (doc: Document) => {
    setIsIngestingId(doc.id);
    setActionError(null);
    try {
      await api.documents.ingest(doc.id);
      showToast(`Indexed "${doc.title}" successfully.`, 'success');
      onRefresh();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to process this document.';
      setActionError(msg);
      showToast(msg, 'error');
    } finally {
      setIsIngestingId(null);
    }
  };

  const filteredDocs = documents.filter((doc) => {
    if (filterType !== 'all' && doc.doc_type !== filterType) return false;
    return true;
  });

  const handleDownload = async (doc: Document) => {
    setActionError(null);
    try {
      const blob = await api.documents.downloadBlob(doc.id);
      const url = window.URL.createObjectURL(blob);
      const a = window.document.createElement('a');
      a.href = url;
      a.download = `${doc.title}.pdf`;
      window.document.body.appendChild(a);
      a.click();
      window.URL.revokeObjectURL(url);
      window.document.body.removeChild(a);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to download document.';
      setActionError(msg);
      showToast(msg, 'error');
    }
  };

  const handleConfirmDelete = async () => {
    if (!docPendingDelete) return;
    const target = docPendingDelete;
    setIsDeletingId(target.id);
    setActionError(null);
    try {
      await api.documents.delete(target.id);
      setDocPendingDelete(null);
      showToast(`Removed "${target.title}".`, 'success');
      onRefresh();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to remove document.';
      setActionError(msg);
      showToast(msg, 'error');
    } finally {
      setIsDeletingId(null);
    }
  };

  const formatFileSize = (bytes: number): string => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  };

  return (
    <div className="rounded-2xl bg-white border border-slate-200 p-5 sm:p-6 flex flex-col h-full shadow-card">
      {/* Header */}
      <div className="flex flex-col gap-3 pb-4 border-b border-slate-100">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2.5">
              <div className="p-2 rounded-xl bg-teal-50 text-teal-700 border border-teal-200 shrink-0">
                <FileText className="w-4 h-4" aria-hidden="true" />
              </div>
              <h2 className="text-sm font-bold text-slate-900">Attached Medical Documents</h2>
            </div>
            <p className="text-xs text-slate-500 mt-1">
              Patient: <span className="text-teal-800 font-semibold">{patientName}</span> •{' '}
              {documents.length} document{documents.length === 1 ? '' : 's'} available
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <label htmlFor="doc-category-filter" className="sr-only">
                Filter documents by category
              </label>
              <select
                id="doc-category-filter"
                value={filterType}
                onChange={(e) => setFilterType(e.target.value)}
                className="appearance-none px-3 py-1.5 rounded-lg bg-slate-50 border border-slate-200 text-slate-700 text-xs font-medium focus:outline-none focus:border-teal-600 pr-8"
              >
                <option value="all">All Categories</option>
                <option value="patient_record">Patient Record</option>
                <option value="lab_report">Laboratory Report</option>
                <option value="discharge_summary">Discharge Summary</option>
                <option value="research_paper">Research Paper</option>
                <option value="clinical_guideline">Clinical Guideline</option>
              </select>
              <Filter className="w-3.5 h-3.5 text-slate-500 absolute right-2.5 top-2 pointer-events-none" aria-hidden="true" />
            </div>

            <button
              type="button"
              onClick={() => setIsSearchOpen(true)}
              className="px-3 py-1.5 rounded-lg bg-white hover:bg-slate-50 text-slate-700 border border-slate-200 text-xs font-semibold transition-colors flex items-center gap-1.5 cursor-pointer shadow-xs"
            >
              <Search className="w-3.5 h-3.5 text-teal-700" aria-hidden="true" />
              <span>Search Evidence</span>
            </button>

            {user?.role !== 'demo' && user?.role !== 'patient' && (
              <button
                type="button"
                onClick={() => setIsUploadOpen(true)}
                className="px-3.5 py-1.5 rounded-lg bg-teal-700 hover:bg-teal-800 text-white text-xs font-semibold shadow-xs transition-colors flex items-center gap-1.5 cursor-pointer"
              >
                <Upload className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Add Document</span>
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Free-tier storage disclosure */}
      <div className="mt-4 p-2.5 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900 flex items-start gap-2">
        <AlertTriangle className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" aria-hidden="true" />
        <span>
          This free demo keeps uploaded PDFs in temporary server storage. They may disappear
          after a restart or redeploy; the curated demonstration documents are restored
          automatically. All records are synthetic.
        </span>
      </div>

      {actionError && (
        <AlertBanner variant="error" className="mt-3" onDismiss={() => setActionError(null)}>
          {actionError}
        </AlertBanner>
      )}

      {/* Documents List */}
      <div className="flex-1 overflow-y-auto mt-4 space-y-2.5 pr-1">
        {filteredDocs.length === 0 ? (
          <EmptyState
            icon={<FileText className="w-6 h-6" />}
            title={filterType === 'all' ? 'No medical documents found' : 'No matching documents'}
            description={
              filterType === 'all'
                ? 'Add clinical PDF summaries, discharge instructions, or laboratory reports to organize patient records.'
                : 'Try switching the category filter to see other attached documents.'
            }
            action={
              user?.role !== 'demo' && user?.role !== 'patient' && filterType === 'all' ? (
                <button
                  type="button"
                  onClick={() => setIsUploadOpen(true)}
                  className="px-3.5 py-2 rounded-lg bg-teal-50 hover:bg-teal-100 text-teal-800 text-xs font-semibold transition-colors border border-teal-200 inline-flex items-center gap-1.5 cursor-pointer"
                >
                  <Upload className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Add First Document</span>
                </button>
              ) : undefined
            }
          />
        ) : (
          filteredDocs.map((doc) => {
            const badge = DOC_TYPE_LABELS[doc.doc_type] || DOC_TYPE_LABELS.patient_record;
            return (
              <div
                key={doc.id}
                className="p-4 rounded-xl bg-slate-50/70 border border-slate-200 hover:border-slate-300 hover:bg-white transition-all flex flex-col sm:flex-row sm:items-center justify-between gap-3"
              >
                <div className="flex items-start gap-3 min-w-0">
                  <div className="p-2.5 rounded-xl bg-white text-teal-700 border border-slate-200 shrink-0 shadow-xs">
                    <FileText className="w-5 h-5" aria-hidden="true" />
                  </div>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h4 className="text-xs font-bold text-slate-900 truncate max-w-sm">
                        {doc.title}
                      </h4>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[11px] font-medium border ${badge.color}`}
                      >
                        {badge.label}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[11px] text-slate-600 mt-1">
                      <span>{formatFileSize(doc.file_size_bytes)}</span>
                      <span aria-hidden="true">•</span>
                      <span>Date: {doc.doc_date || 'Undated'}</span>
                      <span aria-hidden="true">•</span>
                      <span className="font-mono text-slate-500">
                        SHA: {(doc.file_hash_sha256 || doc.id || '').substring(0, 8)}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[11px] text-slate-600 mt-1.5">
                      <span>
                        <span className="font-semibold text-slate-800">v{doc.version}</span> record
                      </span>
                      <span aria-hidden="true">•</span>
                      {renderIngestionStatus(doc.ingestion_status)}
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0 self-end sm:self-center">
                  {doc.ingestion_status !== 'completed' && user?.role !== 'demo' && user?.role !== 'patient' && (
                    <button
                      type="button"
                      onClick={() => handleIngest(doc)}
                      disabled={isIngestingId === doc.id}
                      aria-label={`Process and index ${doc.title}`}
                      className="px-2.5 py-1.5 rounded-lg bg-teal-50 hover:bg-teal-100 text-teal-800 border border-teal-200 text-xs font-semibold flex items-center gap-1 transition-colors disabled:opacity-50 cursor-pointer"
                      title="Examine and Index Content"
                    >
                      {isIngestingId === doc.id ? (
                        <>
                          <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
                          <span>Examining...</span>
                        </>
                      ) : (
                        <>
                          <Check className="w-3.5 h-3.5 text-teal-700" aria-hidden="true" />
                          <span>Process</span>
                        </>
                      )}
                    </button>
                  )}

                  <button
                    type="button"
                    onClick={() => setInspectingDocument(doc)}
                    aria-label={`Inspect extracted passages for ${doc.title}`}
                    className="p-2 rounded-lg bg-white hover:bg-slate-100 text-slate-600 hover:text-slate-900 border border-slate-200 transition-colors cursor-pointer"
                    title="Inspect Extracted Evidence"
                  >
                    <Eye className="w-4 h-4" aria-hidden="true" />
                  </button>

                  <button
                    type="button"
                    onClick={() => handleDownload(doc)}
                    aria-label={`Download PDF ${doc.title}`}
                    className="p-2 rounded-lg bg-white hover:bg-slate-100 text-slate-600 hover:text-slate-900 border border-slate-200 transition-colors cursor-pointer"
                    title="Download Original PDF"
                  >
                    <Download className="w-4 h-4" aria-hidden="true" />
                  </button>

                  {user?.role !== 'demo' && user?.role !== 'patient' && (
                    <button
                      type="button"
                      onClick={() => setDocPendingDelete(doc)}
                      disabled={isDeletingId === doc.id}
                      aria-label={`Remove document ${doc.title}`}
                      className="p-2 rounded-lg bg-white hover:bg-rose-50 text-slate-500 hover:text-rose-700 border border-slate-200 transition-colors disabled:opacity-50 cursor-pointer"
                      title="Remove Document"
                    >
                      <Trash2 className="w-4 h-4" aria-hidden="true" />
                    </button>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Styled Delete Confirmation Dialog */}
      <ConfirmDialog
        isOpen={!!docPendingDelete}
        onClose={() => setDocPendingDelete(null)}
        onConfirm={handleConfirmDelete}
        title="Remove Medical Document"
        description={
          docPendingDelete
            ? `Are you sure you want to remove "${docPendingDelete.title}" from ${patientName}'s record? Its indexed passages will also be removed from search.`
            : ''
        }
        confirmLabel="Remove Document"
        loading={!!isDeletingId}
        variant="danger"
      />

      {/* Upload Modal */}
      <DocumentUploadModal
        isOpen={isUploadOpen}
        onClose={() => setIsUploadOpen(false)}
        patientId={patientId}
        patientName={patientName}
        onDocumentUploaded={(doc) => {
          showToast(`Uploaded "${doc.title}".`, 'success');
          onRefresh();
        }}
      />

      {/* Chunk Inspector Modal */}
      {inspectingDocument && (
        <ChunkInspectorModal
          isOpen={!!inspectingDocument}
          onClose={() => setInspectingDocument(null)}
          documentId={inspectingDocument.id}
          documentTitle={inspectingDocument.title}
        />
      )}

      {/* Search Evidence Modal */}
      <SemanticSearchModal
        isOpen={isSearchOpen}
        onClose={() => setIsSearchOpen(false)}
        patientId={patientId}
        patientName={patientName}
      />
    </div>
  );
};
