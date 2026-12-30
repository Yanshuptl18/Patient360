import React from 'react';
import { Lock, Sparkles, ShieldCheck } from 'lucide-react';
import { DemoRoleSelector } from '../../components/DemoRoleSelector';
import { Modal } from '../../components/ui';

interface LoginModalProps {
  isOpen: boolean;
  onClose: () => void;
}

/**
 * Demo-first access portal.
 *
 * Patient360's demonstration product authenticates through the five predefined demo
 * accounts only. Email OTP, registration, and email verification are intentionally absent
 * from this flow (the legacy backend OTP endpoints remain disabled for the demo product).
 */
export const LoginModal: React.FC<LoginModalProps> = ({ isOpen, onClose }) => {
  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Demo Access Portal"
      subtitle="Select one of the five predefined demonstration accounts"
      icon={<Lock className="w-5 h-5" />}
      maxWidthClass="max-w-5xl"
      closeLabel="Close demo access portal"
    >
      <div className="mb-4 p-3 rounded-xl bg-teal-50/75 border border-teal-200 text-xs text-teal-900 flex items-start gap-2.5">
        <ShieldCheck className="w-4 h-4 text-teal-700 shrink-0 mt-0.5" aria-hidden="true" />
        <span>
          Demonstration accounts only. All patient records are synthetic, access is role-based,
          and patient-level isolation remains enforced by the backend.
        </span>
      </div>

      <div className="mb-3 text-xs font-semibold text-slate-700 flex items-center gap-1.5">
        <Sparkles className="w-3.5 h-3.5 text-teal-700" aria-hidden="true" />
        <span>Available demo accounts</span>
      </div>

      <DemoRoleSelector onSuccess={onClose} compact />

      <div className="mt-5 pt-4 border-t border-slate-100 text-center text-xs text-slate-500">
        Protected under institutional security and patient confidentiality protocols.
      </div>
    </Modal>
  );
};
