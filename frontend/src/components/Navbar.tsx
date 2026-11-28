import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  PlusCircle,
  Shield,
  Menu,
  WifiOff,
  Download,
  RefreshCw,
  AlertCircle,
  LogIn,
  X
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { usePWA } from '../context/PWAContext';
import { UserRole } from '../types';

interface NavbarProps {
  onOpenMobileMenu?: () => void;
}

export const Navbar: React.FC<NavbarProps> = ({ onOpenMobileMenu }) => {
  const { user, role, isAuthenticated, isDemoMode, login, register, logout, switchDemoRole } = useAuth();
  const { isOnline, pendingDraftCount, canInstall, promptInstall, syncAllDrafts, syncing } = usePWA();
  const navigate = useNavigate();

  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [organization, setOrganization] = useState('Bengaluru Citizen');
  const [authError, setAuthError] = useState<string | null>(null);
  const [authSubmitting, setAuthSubmitting] = useState(false);

  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    setAuthSubmitting(true);
    try {
      if (authMode === 'login') {
        await login(email, password);
      } else {
        await register(email, fullName, password, organization);
      }
      setAuthModalOpen(false);
      setEmail('');
      setPassword('');
      navigate('/');
    } catch (err: any) {
      setAuthError(err.message || 'Authentication failed.');
    } finally {
      setAuthSubmitting(false);
    }
  };

  const handleRoleChange = async (e: React.ChangeEvent<HTMLSelectElement>) => {
    const newRole = e.target.value as UserRole;
    await switchDemoRole(newRole);
    navigate('/');
  };

  return (
    <header className="h-14 sm:h-16 bg-[#172B3A] lg:bg-white border-b border-white/10 lg:border-[#DDE4EC] px-3 sm:px-6 flex items-center justify-between gap-2 z-20 flex-shrink-0">
      {/* Left: Mobile Menu / Brand + Environment Notice */}
      <div className="flex items-center gap-2.5 min-w-0">
        {['operator', 'admin'].includes(role) && (
          <button
            onClick={onOpenMobileMenu}
            aria-label="Open menu"
            className="lg:hidden p-2 rounded-lg text-white hover:bg-white/10 transition"
          >
            <Menu className="w-5 h-5" />
          </button>
        )}

        <div className="flex items-center gap-2 lg:hidden">
          <img src="/icon-192.svg" alt="CivicPulse" className="w-7 h-7 rounded-md" />
          <span className="font-bold text-sm text-white tracking-tight">CivicPulse</span>
        </div>

        <span className="hidden lg:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-[#F6F8FA] text-[#263746] border border-[#DDE4EC] text-xs font-medium">
          <Shield className="w-3.5 h-3.5 text-[#167C80]" />
          <span>Bengaluru Municipal Road Operations</span>
        </span>
      </div>

      {/* Right: Offline / Sync Badge, Install PWA, Role Switcher, Report Action */}
      <div className="flex items-center gap-2 sm:gap-3">
        {/* Offline / Draft Sync Status */}
        {!isOnline && (
          <span className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-red-50 text-[#DC4C4C] border border-red-200 text-[11px] font-semibold">
            <WifiOff className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Offline</span>
          </span>
        )}

        {pendingDraftCount > 0 && (
          <button
            onClick={() => (isOnline ? syncAllDrafts() : navigate('/my-reports'))}
            disabled={syncing}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-amber-50 hover:bg-amber-100 text-[#9A6700] border border-amber-200 text-[11px] font-semibold transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${syncing ? 'animate-spin' : ''}`} />
            <span>{pendingDraftCount} Draft{pendingDraftCount > 1 ? 's' : ''}</span>
          </button>
        )}

        {canInstall && (
          <button
            onClick={promptInstall}
            className="hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#F6F8FA] hover:bg-slate-200/60 text-[#263746] border border-[#DDE4EC] text-xs font-medium transition"
          >
            <Download className="w-3.5 h-3.5 text-[#167C80]" />
            <span>Install App</span>
          </button>
        )}

        {/* Active Role Switcher (Demo Evaluation Mode Only) */}
        {isDemoMode && (
          <div className="flex items-center gap-1.5 bg-white/10 lg:bg-[#F6F8FA] px-2.5 py-1.5 rounded-lg border border-white/20 lg:border-[#DDE4EC]">
            <Shield className="w-3.5 h-3.5 text-teal-300 lg:text-[#167C80] flex-shrink-0" />
            <span className="hidden md:inline text-xs text-[#5A6B7C] font-medium">Role:</span>
            <select
              value={role}
              onChange={handleRoleChange}
              aria-label="Active Role"
              className="bg-transparent text-xs font-semibold text-white lg:text-[#263746] focus:outline-none cursor-pointer max-w-[115px] sm:max-w-none"
            >
              <option value="operator" className="bg-white text-[#263746]">Operator</option>
              <option value="field_inspector" className="bg-white text-[#263746]">Field Inspector</option>
              <option value="admin" className="bg-white text-[#263746]">Administrator</option>
              <option value="citizen" className="bg-white text-[#263746]">Citizen</option>
            </select>
          </div>
        )}

        {/* Desktop Quick Report Button */}
        <button
          onClick={() => navigate('/report')}
          className="hidden sm:flex items-center gap-1.5 bg-[#167C80] hover:bg-[#116265] text-white text-xs px-3.5 py-2 rounded-lg font-semibold shadow-sm transition"
        >
          <PlusCircle className="w-4 h-4" />
          <span>Report Issue</span>
        </button>

        {/* Account / Sign In Button */}
        <button
          type="button"
          onClick={() => setAuthModalOpen(true)}
          className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-white/10 lg:bg-[#F6F8FA] hover:bg-slate-200/60 text-white lg:text-[#263746] border border-white/20 lg:border-[#DDE4EC] text-xs font-medium transition"
        >
          <LogIn className="w-3.5 h-3.5 text-teal-300 lg:text-[#167C80]" />
          <span>{isAuthenticated ? 'Account' : 'Sign In'}</span>
        </button>

        {/* User Avatar Pill (Desktop) */}
        <div className="hidden xl:flex items-center gap-2 pl-2 border-l border-[#DDE4EC] text-xs">
          <div className="w-7 h-7 rounded-full bg-[#172B3A] text-white flex items-center justify-center font-bold text-[11px]">
            {(user?.full_name || 'U').slice(0, 2).toUpperCase()}
          </div>
          <div className="leading-tight">
            <div className="font-semibold text-[#263746]">{user?.full_name || 'Guest'}</div>
            <div className="text-[10px] text-[#5A6B7C] capitalize">{user?.role?.replace(/_/g, ' ') || 'Citizen'}</div>
          </div>
        </div>
      </div>

      {/* Real Multi-User Sign In / Registration Modal */}
      {authModalOpen && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-[#DDE4EC] max-w-md w-full p-6 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-bold text-[#263746]">
                {authMode === 'login' ? 'Sign In to CivicPulse AI' : 'Create Citizen Account'}
              </h2>
              <button
                type="button"
                onClick={() => setAuthModalOpen(false)}
                className="p-1 rounded-lg text-[#5A6B7C] hover:bg-[#F6F8FA]"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {isAuthenticated && user && (
              <div className="p-3 rounded-lg bg-[#F6F8FA] border border-[#DDE4EC] text-xs flex items-center justify-between">
                <div>
                  <span className="font-semibold text-[#263746] block">{user.full_name}</span>
                  <span className="text-[#5A6B7C]">{user.email} &middot; {user.role.replace(/_/g, ' ')}</span>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    logout();
                    setAuthModalOpen(false);
                  }}
                  className="px-2.5 py-1 rounded bg-red-50 text-[#DC4C4C] border border-red-200 font-semibold"
                >
                  Sign Out
                </button>
              </div>
            )}

            <div className="flex gap-2 border-b border-[#DDE4EC] pb-2 text-xs font-semibold">
              <button
                type="button"
                onClick={() => { setAuthMode('login'); setAuthError(null); }}
                className={`px-3 py-1.5 rounded-lg ${authMode === 'login' ? 'bg-[#167C80] text-white' : 'text-[#5A6B7C] hover:bg-[#F6F8FA]'}`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => { setAuthMode('register'); setAuthError(null); }}
                className={`px-3 py-1.5 rounded-lg ${authMode === 'register' ? 'bg-[#167C80] text-white' : 'text-[#5A6B7C] hover:bg-[#F6F8FA]'}`}
              >
                Register Account
              </button>
            </div>

            {authError && (
              <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-xs text-[#DC4C4C]">
                {authError}
              </div>
            )}

            <form onSubmit={handleAuthSubmit} className="space-y-3 text-xs">
              {authMode === 'register' && (
                <>
                  <div>
                    <label className="block font-semibold text-[#263746] mb-1">Full Name</label>
                    <input
                      type="text"
                      required
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      placeholder="e.g. Karthik Narayan"
                      className="w-full px-3 py-2 rounded-lg border border-[#DDE4EC] bg-[#F6F8FA] text-[#263746]"
                    />
                  </div>
                  <div>
                    <label className="block font-semibold text-[#263746] mb-1">Ward / Organization</label>
                    <input
                      type="text"
                      value={organization}
                      onChange={(e) => setOrganization(e.target.value)}
                      placeholder="e.g. Indiranagar Resident"
                      className="w-full px-3 py-2 rounded-lg border border-[#DDE4EC] bg-[#F6F8FA] text-[#263746]"
                    />
                  </div>
                </>
              )}
              <div>
                <label className="block font-semibold text-[#263746] mb-1">Email</label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@example.com"
                  className="w-full px-3 py-2 rounded-lg border border-[#DDE4EC] bg-[#F6F8FA] text-[#263746]"
                />
              </div>
              <div>
                <label className="block font-semibold text-[#263746] mb-1">Password</label>
                <input
                  type="password"
                  required
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Minimum 6 characters"
                  className="w-full px-3 py-2 rounded-lg border border-[#DDE4EC] bg-[#F6F8FA] text-[#263746]"
                />
              </div>
              <button
                type="submit"
                disabled={authSubmitting}
                className="w-full py-2.5 rounded-lg bg-[#167C80] hover:bg-[#116265] text-white font-semibold transition"
              >
                {authSubmitting ? 'Processing...' : authMode === 'login' ? 'Sign In' : 'Create Account'}
              </button>
            </form>
          </div>
        </div>
      )}
    </header>
  );
};
