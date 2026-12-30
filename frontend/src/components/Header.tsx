import React, { useState } from 'react';
import { Activity, ShieldAlert, BookOpen, LogOut, LogIn, Users, Menu, X } from 'lucide-react';
import { useAuth } from '../features/auth/AuthContext';

interface HeaderProps {
  currentView: 'workspace' | 'about' | 'guide';
  onNavigate: (view: 'workspace' | 'about' | 'guide') => void;
  onOpenLogin: () => void;
  onOpenRoleSwitch?: () => void;
}

const NAV_ITEMS: Array<{ id: 'workspace' | 'about' | 'guide'; label: string }> = [
  { id: 'workspace', label: 'Workspace' },
  { id: 'about', label: 'About Patient360' },
  { id: 'guide', label: 'Clinical Guide' },
];

export const Header: React.FC<HeaderProps> = ({
  currentView,
  onNavigate,
  onOpenLogin,
  onOpenRoleSwitch,
}) => {
  const { user, isAuthenticated, logout, demoMode } = useAuth();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const getRoleBadge = (role?: string) => {
    switch (role) {
      case 'admin':
        return 'bg-purple-50 text-purple-800 border-purple-200';
      case 'doctor':
      case 'reviewer':
        return 'bg-teal-50 text-teal-800 border-teal-200';
      case 'nurse':
        return 'bg-emerald-50 text-emerald-800 border-emerald-200';
      case 'hospital_admin':
        return 'bg-amber-50 text-amber-800 border-amber-200';
      case 'patient':
        return 'bg-sky-50 text-sky-800 border-sky-200';
      case 'researcher':
        return 'bg-indigo-50 text-indigo-800 border-indigo-200';
      default:
        return 'bg-slate-100 text-slate-700 border-slate-200';
    }
  };

  const formatRoleLabel = (role?: string) => {
    if (!role) return '';
    if (role === 'hospital_admin') return 'Hospital Admin';
    if (role === 'reviewer') return 'Doctor / Reviewer';
    return role.charAt(0).toUpperCase() + role.slice(1);
  };

  const handleNav = (view: 'workspace' | 'about' | 'guide') => {
    onNavigate(view);
    setMobileMenuOpen(false);
  };

  return (
    <header className="border-b border-slate-200 bg-white/95 backdrop-blur-md sticky top-0 z-40 shadow-xs">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-3">
        {/* Logo and Desktop Navigation */}
        <div className="flex items-center gap-5 min-w-0">
          <button
            type="button"
            onClick={() => handleNav('workspace')}
            aria-label="Go to Patient360 workspace"
            className="flex items-center gap-2.5 text-left cursor-pointer rounded-lg shrink-0"
          >
            <div className="p-2 bg-teal-700 text-white rounded-xl shadow-xs">
              <Activity className="w-5 h-5" aria-hidden="true" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-bold text-lg text-slate-900 tracking-tight">Patient360</span>
                {demoMode && (
                  <span className="hidden sm:inline-flex text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200 uppercase tracking-wider">
                    Demo
                  </span>
                )}
              </div>
              <p className="text-[11px] text-slate-500 hidden sm:block leading-none mt-0.5">
                Clinical Evidence &amp; Medical Intelligence
              </p>
            </div>
          </button>

          <nav aria-label="Main navigation" className="hidden md:flex items-center gap-1 pl-4 border-l border-slate-200">
            {NAV_ITEMS.map((item) => {
              const active = currentView === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleNav(item.id)}
                  aria-current={active ? 'page' : undefined}
                  className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer whitespace-nowrap ${
                    active
                      ? 'bg-teal-50 text-teal-800 border border-teal-200/70'
                      : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100 border border-transparent'
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </nav>
        </div>

        {/* Right Header Elements */}
        <div className="flex items-center gap-2 sm:gap-2.5 shrink-0">
          <div className="hidden xl:flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-amber-50 border border-amber-200 text-amber-800 text-[11px] font-medium">
            <ShieldAlert className="w-3.5 h-3.5 text-amber-700 shrink-0" aria-hidden="true" />
            <span>Synthetic Research Demo Only</span>
          </div>

          <button
            type="button"
            onClick={() => handleNav('guide')}
            aria-label="Open Clinical Guide"
            className="hidden sm:flex md:hidden items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-50 hover:bg-slate-100 text-slate-700 text-xs font-medium transition-colors border border-slate-200 cursor-pointer"
          >
            <BookOpen className="w-3.5 h-3.5 text-teal-700" aria-hidden="true" />
            <span>Guide</span>
          </button>

          {isAuthenticated && user ? (
            <div className="flex items-center gap-2 pl-2 border-l border-slate-200">
              <div className="flex items-center gap-2 bg-slate-50 px-2.5 py-1 rounded-xl border border-slate-200">
                <div
                  aria-hidden="true"
                  className="w-7 h-7 rounded-full bg-teal-100 border border-teal-200 flex items-center justify-center text-teal-800 text-xs font-bold shrink-0"
                >
                  {user.full_name[0]}
                </div>
                <div className="hidden sm:block text-left">
                  <div className="text-xs font-semibold text-slate-900 leading-tight max-w-[140px] truncate">
                    {user.full_name}
                  </div>
                  <span className={`inline-block text-[10px] uppercase px-1.5 py-0.5 rounded border font-semibold leading-none mt-0.5 ${getRoleBadge(user.role)}`}>
                    {formatRoleLabel(user.role)}
                  </span>
                </div>
              </div>

              {demoMode && (
                <button
                  type="button"
                  onClick={onOpenRoleSwitch || onOpenLogin}
                  title="Switch Demo Role"
                  aria-label="Switch demo role"
                  className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-teal-50 hover:bg-teal-100 text-teal-800 border border-teal-200 text-xs font-semibold transition-colors cursor-pointer"
                >
                  <Users className="w-3.5 h-3.5 text-teal-700" aria-hidden="true" />
                  <span className="hidden lg:inline">Switch Role</span>
                </button>
              )}

              <button
                type="button"
                onClick={logout}
                title="Sign Out"
                aria-label="Sign out"
                className="p-2 rounded-lg bg-slate-50 hover:bg-rose-50 hover:text-rose-700 text-slate-600 border border-slate-200 transition-colors cursor-pointer"
              >
                <LogOut className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={onOpenLogin}
              className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-teal-700 hover:bg-teal-800 text-white text-xs font-semibold shadow-xs transition-colors cursor-pointer"
            >
              <LogIn className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Demo Access</span>
            </button>
          )}

          {/* Mobile navigation toggle */}
          <button
            type="button"
            onClick={() => setMobileMenuOpen((prev) => !prev)}
            aria-label={mobileMenuOpen ? 'Close navigation menu' : 'Open navigation menu'}
            aria-expanded={mobileMenuOpen}
            className="flex md:hidden p-2 rounded-lg bg-slate-50 hover:bg-slate-100 text-slate-700 border border-slate-200 transition-colors cursor-pointer"
          >
            {mobileMenuOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
          </button>
        </div>
      </div>

      {/* Mobile Navigation Drawer */}
      {mobileMenuOpen && (
        <nav
          aria-label="Mobile navigation"
          className="md:hidden border-t border-slate-200 bg-white px-4 py-3 space-y-1 shadow-card animate-fade-in"
        >
          {NAV_ITEMS.map((item) => {
            const active = currentView === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => handleNav(item.id)}
                aria-current={active ? 'page' : undefined}
                className={`w-full text-left px-3 py-2 rounded-lg text-sm font-medium transition-colors cursor-pointer ${
                  active
                    ? 'bg-teal-50 text-teal-800 border border-teal-200/70'
                    : 'text-slate-700 hover:bg-slate-50'
                }`}
              >
                {item.label}
              </button>
            );
          })}
          {demoMode && (
            <div className="pt-2 mt-2 border-t border-slate-100 flex items-center gap-1.5 px-3 text-[11px] text-amber-800">
              <ShieldAlert className="w-3.5 h-3.5 text-amber-700 shrink-0" aria-hidden="true" />
              <span>Synthetic demonstration data only — not for clinical care.</span>
            </div>
          )}
        </nav>
      )}
    </header>
  );
};
