import React, { useState, useRef } from 'react';
import { UploadCloud, FileText } from 'lucide-react';
import { Document, DocType } from '../../types';
import { AlertBanner, Button, Modal } from '../../components/ui';
import api from '../../services/api';

interface DocumentUploadModalProps {
  isOpen: boolean;
  onClose: () => void;
  patientId: string;
  patientName: string;
  onDocumentUploaded: (document: Document, isDuplicate?: boolean) => void;
}

export const DocumentUploadModal: React.FC<DocumentUploadModalProps> = ({
  isOpen,
  onClose,
  patientId,
  patientName,
  onDocumentUploaded,
}) => {
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [title, setTitle] = useState('');
  const [docType, setDocType] = useState<DocType>('patient_record');
  const [docDate, setDocDate] = useState<string>(new Date().toISOString().split('T')[0]);
  const [isDragging, setIsDragging] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleFileSelection = (file: File) => {
    if (!file.name.toLowerCase().endsWith('.pdf') && file.type !== 'application/pdf') {
      setError('Only PDF documents (.pdf) are permitted.');
      return;
    }
    if (file.size > 25 * 1024 * 1024) {
      setError('File exceeds maximum size ceiling of 25 MB.');
      return;
    }
    setSelectedFile(file);
    setError(null);
    if (!title) {
      setTitle(file.name.replace(/\.pdf$/i, ''));
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleFileSelection(e.dataTransfer.files[0]);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile) {
      setError('Please select a PDF document to upload.');
      return;
    }
    if (!title.trim()) {
      setError('Document title is required.');
      return;
    }

    setIsUploading(true);
    setError(null);

    const formData = new FormData();
    formData.append('file', selectedFile);
    formData.append('title', title.trim());
    formData.append('doc_type', docType);
    if (docDate) formData.append('doc_date', docDate);
    formData.append('patient_id', patientId);

    try {
      const created = await api.documents.upload(formData);
      onDocumentUploaded(created);
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'An unexpected error occurred while uploading document.');
    } finally {
      setIsUploading(false);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Add Medical Document"
      subtitle={
        <>
          Attaching to patient dossier: <span className="text-teal-800 font-semibold">{patientName}</span>
        </>
      }
      icon={<UploadCloud className="w-5 h-5" />}
      closeLabel="Close upload dialog"
    >
      {error && (
        <AlertBanner variant="error" className="mb-3" onDismiss={() => setError(null)}>
          {error}
        </AlertBanner>
      )}

      <AlertBanner variant="warning" className="mb-4">
        Uploads on this free demo are temporary and may be lost when the backend restarts or redeploys. Do not upload real patient information.
      </AlertBanner>

      <form onSubmit={handleSubmit} className="space-y-4">
        {/* Keyboard-accessible Dropzone */}
        <div
          role="button"
          tabIndex={0}
          aria-label="Choose a PDF file to upload"
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              fileInputRef.current?.click();
            }
          }}
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
          onClick={() => fileInputRef.current?.click()}
          className={`border-2 border-dashed rounded-xl p-6 text-center cursor-pointer transition-colors ${
            isDragging
              ? 'border-teal-600 bg-teal-50/60'
              : selectedFile
              ? 'border-teal-400 bg-teal-50/30'
              : 'border-slate-300 hover:border-teal-400 bg-slate-50'
          }`}
        >
          <input
            type="file"
            ref={fileInputRef}
            accept=".pdf,application/pdf"
            className="hidden"
            onChange={(e) => {
              if (e.target.files && e.target.files[0]) {
                handleFileSelection(e.target.files[0]);
              }
            }}
          />

          {selectedFile ? (
            <div className="flex items-center justify-center gap-3">
              <FileText className="w-8 h-8 text-teal-700 shrink-0" aria-hidden="true" />
              <div className="text-left min-w-0">
                <p className="text-xs font-bold text-slate-900 truncate">{selectedFile.name}</p>
                <p className="text-xs text-slate-500">
                  {(selectedFile.size / (1024 * 1024)).toFixed(2)} MB • PDF Ready
                </p>
              </div>
            </div>
          ) : (
            <div>
              <UploadCloud className="w-8 h-8 text-slate-500 mx-auto mb-2" aria-hidden="true" />
              <p className="text-xs font-semibold text-slate-800">
                Click to browse or drag and drop PDF file here
              </p>
              <p className="text-xs text-slate-500 mt-1">
                Supported format: PDF up to 25 MB
              </p>
            </div>
          )}
        </div>

        <div>
          <label htmlFor="upload-doc-title" className="block text-xs font-semibold text-slate-700 mb-1">
            Document Title
          </label>
          <input
            id="upload-doc-title"
            type="text"
            required
            placeholder="e.g. Oncology Consultation Summary 2024-03"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="w-full px-3 py-2 rounded-xl bg-white border border-slate-300 text-slate-900 text-xs focus:outline-none focus:border-teal-600"
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label htmlFor="upload-doc-type" className="block text-xs font-semibold text-slate-700 mb-1">
              Document Category
            </label>
            <select
              id="upload-doc-type"
              value={docType}
              onChange={(e) => setDocType(e.target.value as DocType)}
              className="w-full px-3 py-2 rounded-xl bg-white border border-slate-300 text-slate-900 text-xs focus:outline-none focus:border-teal-600"
            >
              <option value="patient_record">Patient Record / Clinical Note</option>
              <option value="lab_report">Laboratory Report</option>
              <option value="discharge_summary">Discharge Summary</option>
              <option value="research_paper">Research Paper</option>
              <option value="clinical_guideline">Clinical Guideline</option>
            </select>
          </div>

          <div>
            <label htmlFor="upload-doc-date" className="block text-xs font-semibold text-slate-700 mb-1">
              Document Date
            </label>
            <input
              id="upload-doc-date"
              type="date"
              value={docDate}
              onChange={(e) => setDocDate(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-white border border-slate-300 text-slate-900 text-xs focus:outline-none focus:border-teal-600"
            />
          </div>
        </div>

        <div className="pt-4 flex items-center justify-end gap-2.5 border-t border-slate-100">
          <Button variant="secondary" onClick={onClose} disabled={isUploading}>
            Cancel
          </Button>
          <Button
            type="submit"
            variant="primary"
            loading={isUploading}
            disabled={!selectedFile}
            icon={<FileText className="w-3.5 h-3.5" />}
          >
            {isUploading ? 'Adding Document...' : 'Upload Document'}
          </Button>
        </div>
      </form>
    </Modal>
  );
};
