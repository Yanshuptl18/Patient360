import React from 'react';
import { X, Lock, Sparkles, ShieldCheck } from 'lucide-react';
import { DemoRoleSelector } from '../../components/DemoRoleSelector';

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
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-start sm:items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm animate-fade-in overflow-y-auto">
      <div className="bg-white border border-slate-200 rounded-3xl w-full p-6 sm:p-8 shadow-xl relative my-4 max-h-[90vh] overflow-y-auto text-slate-900 max-w-5xl">
        <button
          onClick={onClose}
          aria-label="Close demo access portal"
          className="absolute top-5 right-5 p-1.5 rounded-xl text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors cursor-pointer"
        >
          <X className="w-5 h-5" />
        </button>

        <div className="flex items-center space-x-3 mb-4">
          <div className="p-2.5 rounded-2xl bg-teal-50 text-teal-700 border border-teal-200">
            <Lock className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-xl font-bold text-slate-900 tracking-tight">Demo Access Portal</h2>
            <p className="text-xs text-slate-500">
              Select one of the five predefined demonstration accounts
            </p>
          </div>
        </div>

        <div className="mb-5 p-3 rounded-2xl bg-teal-50/70 border border-teal-200 text-xs text-teal-900 flex items-start space-x-2">
          <ShieldCheck className="w-4 h-4 text-teal-700 shrink-0 mt-0.5" />
          <span>
            Demonstration accounts only. All patient records are synthetic, access is
            role-based, and patient-level isolation remains enforced by the backend.
          </span>
        </div>

        <div className="mb-4 text-xs font-semibold text-slate-600 flex items-center space-x-1.5">
          <Sparkles className="w-3.5 h-3.5 text-teal-700" />
          <span>Available demo accounts</span>
        </div>

        <DemoRoleSelector onSuccess={onClose} compact />

        <div className="mt-6 pt-4 border-t border-slate-100 text-center text-[11px] text-slate-500">
          Protected under institutional security and patient confidentiality protocols.
        </div>
      </div>
    </div>
  );
};
