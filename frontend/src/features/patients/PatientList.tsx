import React, { useState, useEffect, useCallback } from 'react';
import {
  Users,
  Search,
  UserPlus,
  FileText,
  Calendar,
  Activity,
  ChevronRight,
  Shield,
} from 'lucide-react';
import { Patient } from '../../types';
import { useAuth } from '../auth/AuthContext';
import { AlertBanner, EmptyState, ListSkeleton } from '../../components/ui';
import { CreatePatientModal } from './CreatePatientModal';
import api from '../../services/api';

interface PatientListProps {
  selectedPatientId: string | null;
  onSelectPatient: (patient: Patient) => void;
}

export const PatientList: React.FC<PatientListProps> = ({
  selectedPatientId,
  onSelectPatient,
}) => {
  const { token, user } = useAuth();
  const [patients, setPatients] = useState<Patient[]>([]);
  const [search, setSearch] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isCreateOpen, setIsCreateOpen] = useState(false);

  const selectedPatientIdRef = React.useRef(selectedPatientId);
  selectedPatientIdRef.current = selectedPatientId;

  const onSelectPatientRef = React.useRef(onSelectPatient);
  onSelectPatientRef.current = onSelectPatient;

  const fetchPatients = useCallback(async () => {
    if (!token) return;
    setIsLoading(true);
    setError(null);
    try {
      const data = await api.patients.list(search ? { search } : undefined);
      setPatients(data);

      if (data.length > 0 && !selectedPatientIdRef.current) {
        const primary = data.find((p) => p.mrn_synthetic === 'SYNTH-10001') || data[0];
        onSelectPatientRef.current(primary);
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'We could not load the patient records.');
    } finally {
      setIsLoading(false);
    }
  }, [token, search]);

  useEffect(() => {
    fetchPatients();
  }, [fetchPatients]);

  const handlePatientCreated = (newPatient: Patient) => {
    setPatients((prev) => [newPatient, ...prev]);
    onSelectPatient(newPatient);
  };

  return (
    <div className="rounded-2xl bg-white border border-slate-200 p-5 flex flex-col h-full shadow-card">
      {/* Header */}
      <div className="flex items-center justify-between gap-2 pb-4 border-b border-slate-100">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="p-2 rounded-xl bg-teal-50 text-teal-700 border border-teal-200 shrink-0">
            <Users className="w-4 h-4" aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <h2 className="text-sm font-bold text-slate-900 truncate">Authorized Patient Records</h2>
            <p className="text-xs text-slate-500">
              {patients.length} accessible record{patients.length === 1 ? '' : 's'}
            </p>
          </div>
        </div>

        {user?.role !== 'demo' && user?.role !== 'patient' && (
          <button
            type="button"
            onClick={() => setIsCreateOpen(true)}
            aria-label="Register new patient record"
            className="px-2.5 py-1.5 rounded-lg bg-teal-50 hover:bg-teal-100 text-teal-800 border border-teal-200 transition-colors text-xs font-semibold flex items-center gap-1 cursor-pointer shrink-0"
            title="Register Patient Dossier"
          >
            <UserPlus className="w-3.5 h-3.5" aria-hidden="true" />
            <span className="hidden sm:inline">Add</span>
          </button>
        )}
      </div>

      {/* Search Input */}
      <div className="mt-4 relative">
        <label htmlFor="patient-filter-input" className="sr-only">
          Filter patient records by name, identifier, or condition
        </label>
        <input
          id="patient-filter-input"
          type="text"
          placeholder="Filter by name, MRN, or condition..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="w-full px-3 py-2 pl-9 rounded-xl bg-slate-50 border border-slate-200 text-slate-900 text-xs placeholder-slate-500 focus:outline-none focus:border-teal-600 focus:bg-white transition-colors"
        />
        <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-2.5 pointer-events-none" aria-hidden="true" />
      </div>

      {/* Patient List Container */}
      <div className="flex-1 overflow-y-auto mt-4 space-y-2 pr-1">
        {isLoading ? (
          <ListSkeleton rows={4} />
        ) : error ? (
          <AlertBanner variant="error" title="Could not load patients">
            {error}
          </AlertBanner>
        ) : patients.length === 0 ? (
          <EmptyState
            icon={<Shield className="w-6 h-6" />}
            title="No authorized patients found"
            description={
              search
                ? 'Try adjusting your search criteria.'
                : 'No records exist in this authorized cohort.'
            }
          />
        ) : (
          patients.map((p) => {
            const isSelected = p.id === selectedPatientId;
            return (
              <button
                key={p.id}
                type="button"
                aria-pressed={isSelected}
                onClick={() => onSelectPatient(p)}
                className={`w-full text-left p-3.5 rounded-xl cursor-pointer transition-all border ${
                  isSelected
                    ? 'bg-teal-50/85 border-teal-400 shadow-xs'
                    : 'bg-white border-slate-200 hover:border-slate-300 hover:bg-slate-50/70'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-xs font-bold text-slate-900">
                        {p.first_name} {p.last_name}
                      </span>
                      <span className="font-mono text-[10px] px-1.5 py-0.5 rounded-md bg-slate-100 text-slate-700 border border-slate-200">
                        {p.mrn_synthetic}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-slate-600 mt-1">
                      <span className="inline-flex items-center gap-1">
                        <Calendar className="w-3 h-3 text-slate-500" aria-hidden="true" />
                        <span>DOB: {p.date_of_birth}</span>
                      </span>
                      <span aria-hidden="true">•</span>
                      <span>{p.gender}</span>
                    </div>

                    {p.primary_condition && (
                      <div className="flex items-center gap-1 text-[11px] text-teal-800 mt-1.5 font-medium min-w-0">
                        <Activity className="w-3 h-3 shrink-0 text-teal-700" aria-hidden="true" />
                        <span className="truncate">{p.primary_condition}</span>
                      </div>
                    )}
                  </div>

                  <div className="flex flex-col items-end gap-2 shrink-0">
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-slate-100 border border-slate-200 text-[11px] text-slate-700 font-medium">
                      <FileText className="w-3 h-3 text-teal-700" aria-hidden="true" />
                      <span>{p.document_count ?? 0}</span>
                    </span>
                    <ChevronRight
                      aria-hidden="true"
                      className={`w-4 h-4 transition-transform ${
                        isSelected ? 'text-teal-700 translate-x-0.5' : 'text-slate-400'
                      }`}
                    />
                  </div>
                </div>
              </button>
            );
          })
        )}
      </div>

      {/* Creation Modal */}
      <CreatePatientModal
        isOpen={isCreateOpen}
        onClose={() => setIsCreateOpen(false)}
        onPatientCreated={handlePatientCreated}
      />
    </div>
  );
};
