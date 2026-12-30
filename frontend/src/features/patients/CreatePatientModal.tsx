import React, { useState } from 'react';
import { UserPlus, Sparkles } from 'lucide-react';
import { Patient, PatientCreate } from '../../types';
import { AlertBanner, Button, Modal } from '../../components/ui';
import api from '../../services/api';

interface CreatePatientModalProps {
  isOpen: boolean;
  onClose: () => void;
  onPatientCreated: (patient: Patient) => void;
}

export const CreatePatientModal: React.FC<CreatePatientModalProps> = ({
  isOpen,
  onClose,
  onPatientCreated,
}) => {
  const [mrn, setMrn] = useState('');
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [dob, setDob] = useState('1980-01-01');
  const [gender, setGender] = useState('Female');
  const [primaryCondition, setPrimaryCondition] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleGenerateSyntheticMRN = () => {
    const randomSuffix = Math.floor(100000 + Math.random() * 900000);
    setMrn(`SYN-${randomSuffix}`);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mrn.trim() || !firstName.trim() || !lastName.trim()) {
      setError('MRN, First Name, and Last Name are required.');
      return;
    }

    setIsSubmitting(true);
    setError(null);

    const payload: PatientCreate = {
      mrn_synthetic: mrn.trim().toUpperCase(),
      first_name: firstName.trim(),
      last_name: lastName.trim(),
      date_of_birth: dob,
      gender,
      primary_condition: primaryCondition.trim() || undefined,
    };

    try {
      const created = await api.patients.create(payload);
      onPatientCreated(created);
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'An unexpected error occurred while creating patient.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Register Patient Record"
      subtitle="De-identified synthetic patient profile for clinical evaluation"
      icon={<UserPlus className="w-5 h-5" />}
      closeLabel="Close register patient dialog"
    >
      {error && (
        <AlertBanner variant="error" className="mb-4" onDismiss={() => setError(null)}>
          {error}
        </AlertBanner>
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <div className="flex items-center justify-between mb-1">
            <label htmlFor="create-patient-mrn" className="text-xs font-semibold text-slate-700">
              Patient Identifier (MRN)
            </label>
            <button
              type="button"
              onClick={handleGenerateSyntheticMRN}
              className="text-xs text-teal-700 hover:text-teal-800 font-medium inline-flex items-center gap-1 cursor-pointer"
            >
              <Sparkles className="w-3 h-3" aria-hidden="true" />
              <span>Auto-Generate</span>
            </button>
          </div>
          <input
            id="create-patient-mrn"
            type="text"
            required
            placeholder="e.g. SYN-100293"
            value={mrn}
            onChange={(e) => setMrn(e.target.value)}
            className="w-full px-3 py-2 rounded-xl bg-white border border-slate-300 text-slate-900 text-xs focus:outline-none focus:border-teal-600 font-mono"
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label htmlFor="create-patient-first" className="block text-xs font-semibold text-slate-700 mb-1">
              First Name
            </label>
            <input
              id="create-patient-first"
              type="text"
              required
              placeholder="e.g. Eleanor"
              value={firstName}
              onChange={(e) => setFirstName(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-white border border-slate-300 text-slate-900 text-xs focus:outline-none focus:border-teal-600"
            />
          </div>
          <div>
            <label htmlFor="create-patient-last" className="block text-xs font-semibold text-slate-700 mb-1">
              Last Name
            </label>
            <input
              id="create-patient-last"
              type="text"
              required
              placeholder="e.g. Vance"
              value={lastName}
              onChange={(e) => setLastName(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-white border border-slate-300 text-slate-900 text-xs focus:outline-none focus:border-teal-600"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label htmlFor="create-patient-dob" className="block text-xs font-semibold text-slate-700 mb-1">
              Date of Birth
            </label>
            <input
              id="create-patient-dob"
              type="date"
              required
              value={dob}
              onChange={(e) => setDob(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-white border border-slate-300 text-slate-900 text-xs focus:outline-none focus:border-teal-600"
            />
          </div>
          <div>
            <label htmlFor="create-patient-gender" className="block text-xs font-semibold text-slate-700 mb-1">
              Gender
            </label>
            <select
              id="create-patient-gender"
              value={gender}
              onChange={(e) => setGender(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-white border border-slate-300 text-slate-900 text-xs focus:outline-none focus:border-teal-600"
            >
              <option value="Female">Female</option>
              <option value="Male">Male</option>
              <option value="Other">Other</option>
            </select>
          </div>
        </div>

        <div>
          <label htmlFor="create-patient-condition" className="block text-xs font-semibold text-slate-700 mb-1">
            Primary Condition (Optional)
          </label>
          <input
            id="create-patient-condition"
            type="text"
            placeholder="e.g. Non-Small Cell Lung Cancer"
            value={primaryCondition}
            onChange={(e) => setPrimaryCondition(e.target.value)}
            className="w-full px-3 py-2 rounded-xl bg-white border border-slate-300 text-slate-900 text-xs focus:outline-none focus:border-teal-600"
          />
        </div>

        <div className="pt-4 flex items-center justify-end gap-2.5 border-t border-slate-100">
          <Button variant="secondary" onClick={onClose} disabled={isSubmitting}>
            Cancel
          </Button>
          <Button
            type="submit"
            variant="primary"
            loading={isSubmitting}
            icon={<UserPlus className="w-3.5 h-3.5" />}
          >
            {isSubmitting ? 'Creating...' : 'Create Patient'}
          </Button>
        </div>
      </form>
    </Modal>
  );
};
