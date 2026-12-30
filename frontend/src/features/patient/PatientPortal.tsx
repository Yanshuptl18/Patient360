import React, { useState } from 'react';
import { Patient, Document } from '../../types';
import { DocumentList } from '../documents/DocumentList';
import { ClinicalRAGPanel } from '../rag/ClinicalRAGPanel';
import { ClinicalTimelinePanel } from '../timeline/ClinicalTimelinePanel';
import {
  Heart,
  FileText,
  Clock,
  MessageSquare,
  ShieldCheck,
  Calendar,
  Info,
  User as UserIcon,
} from 'lucide-react';

interface PatientPortalProps {
  patient: Patient;
  documents: Document[];
  onRefreshDocuments: () => void;
}

export const PatientPortal: React.FC<PatientPortalProps> = ({
  patient,
  documents,
  onRefreshDocuments,
}) => {
  const [activeTab, setActiveTab] = useState<'documents' | 'timeline' | 'rag'>('documents');

  return (
    <div className="space-y-6">
      {/* Patient Profile Card */}
      <div className="rounded-2xl bg-white border border-slate-200 p-5 sm:p-6 shadow-card">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-5">
          <div className="flex items-start sm:items-center gap-4">
            <div className="w-12 h-12 sm:w-14 sm:h-14 rounded-xl bg-teal-50 border border-teal-200 flex items-center justify-center text-teal-700 shrink-0">
              <UserIcon className="w-6 h-6 sm:w-7 sm:h-7" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-lg sm:text-xl font-bold text-slate-900 tracking-tight">
                  {patient.first_name} {patient.last_name}
                </h2>
                <span className="font-mono text-xs px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700 border border-slate-200 font-semibold">
                  Record ID: {patient.mrn_synthetic}
                </span>
                <span className="text-xs px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 font-medium">
                  Active Patient Record
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-600 mt-2">
                <span className="inline-flex items-center gap-1.5">
                  <Calendar className="w-3.5 h-3.5 text-slate-500" aria-hidden="true" />
                  <span>Date of Birth: {patient.date_of_birth}</span>
                </span>
                <span aria-hidden="true">•</span>
                <span>Biological Sex: {patient.gender}</span>
                {patient.primary_condition && (
                  <>
                    <span aria-hidden="true">•</span>
                    <span className="inline-flex items-center gap-1 text-teal-800 font-medium">
                      <Heart className="w-3.5 h-3.5 text-teal-700" aria-hidden="true" />
                      <span>{patient.primary_condition}</span>
                    </span>
                  </>
                )}
              </div>
            </div>
          </div>

          <div className="flex flex-col items-start md:items-end gap-1 text-xs text-slate-500 border-t md:border-t-0 pt-3 md:pt-0 border-slate-100 shrink-0">
            <div className="flex items-center gap-1.5 text-emerald-800 font-semibold">
              <ShieldCheck className="w-4 h-4 text-emerald-600" aria-hidden="true" />
              <span>Isolated Personal Portal</span>
            </div>
            <p className="text-xs text-slate-500 max-w-xs text-left md:text-right">
              Access is strictly confined to your personal authorized medical records.
            </p>
          </div>
        </div>

        <div className="mt-4 p-3 rounded-xl bg-teal-50/75 border border-teal-200 flex items-start gap-2.5 text-xs text-teal-900">
          <Info className="w-4 h-4 text-teal-700 shrink-0 mt-0.5" aria-hidden="true" />
          <div>
            <span className="font-semibold text-slate-900">Personal Record Overview:</span> Review verified medical documents, track your care timeline, or ask questions grounded strictly in your records.
          </div>
        </div>
      </div>

      {/* Patient Tab Navigation */}
      <div
        role="tablist"
        aria-label="Patient portal sections"
        className="flex flex-wrap items-center gap-1 bg-slate-100 p-1 rounded-xl border border-slate-200 w-fit max-w-full"
      >
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'documents'}
          onClick={() => setActiveTab('documents')}
          className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition-colors cursor-pointer ${
            activeTab === 'documents'
              ? 'bg-white text-teal-800 shadow-xs'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          <FileText className="w-3.5 h-3.5" aria-hidden="true" />
          <span>My Medical Documents ({documents.length})</span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'timeline'}
          onClick={() => setActiveTab('timeline')}
          className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition-colors cursor-pointer ${
            activeTab === 'timeline'
              ? 'bg-white text-teal-800 shadow-xs'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          <Clock className="w-3.5 h-3.5" aria-hidden="true" />
          <span>My Medical History Timeline</span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'rag'}
          onClick={() => setActiveTab('rag')}
          className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition-colors cursor-pointer ${
            activeTab === 'rag'
              ? 'bg-white text-teal-800 shadow-xs'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          <MessageSquare className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Ask About My Records</span>
        </button>
      </div>

      <div className="min-h-[580px]">
        {activeTab === 'documents' ? (
          <DocumentList
            patientId={patient.id}
            patientName={`${patient.first_name} ${patient.last_name}`}
            documents={documents}
            onRefresh={onRefreshDocuments}
          />
        ) : activeTab === 'timeline' ? (
          <ClinicalTimelinePanel
            patientId={patient.id}
            patientName={`${patient.first_name} ${patient.last_name}`}
          />
        ) : (
          <ClinicalRAGPanel
            patientId={patient.id}
            patientName={`${patient.first_name} ${patient.last_name}`}
          />
        )}
      </div>
    </div>
  );
};
