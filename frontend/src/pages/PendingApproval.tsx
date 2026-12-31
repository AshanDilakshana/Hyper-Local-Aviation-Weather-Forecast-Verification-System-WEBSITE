import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ClockIcon, LogInIcon, ShieldCheckIcon } from 'lucide-react';
import { AuthShell } from '../components/auth/AuthShell';
import type { PendingUserInfo } from '../contexts/AuthContext';
import { roleMeta } from '../types/auth';

export function PendingApproval() {
  const location = useLocation();
  const stateUser = location.state as PendingUserInfo | null;

  let pendingUser: PendingUserInfo | null = stateUser;
  if (!pendingUser) {
    try {
      const saved = sessionStorage.getItem('pending_approval_user');
      if (saved) pendingUser = JSON.parse(saved);
    } catch {
      pendingUser = null;
    }
  } else {
    try {
      sessionStorage.setItem('pending_approval_user', JSON.stringify(pendingUser));
    } catch {
      // Ignore storage quota errors
    }
  }

  const roleLabel =
    pendingUser && pendingUser.role && roleMeta[pendingUser.role]
      ? roleMeta[pendingUser.role].label
      : 'Operational User';

  return (
    <AuthShell
      eyebrow="Account verification"
      title="Waiting for Administration Approval"
      description="Your access request has been received and is awaiting review by the System Administrator."
      footer={
        <>
          Already approved?{' '}
          <Link
            to="/sign-in"
            className="font-semibold text-accent-pale underline-offset-4 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            Sign in to the console
          </Link>
        </>
      }
    >
      <div className="space-y-5">
        <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-5">
          <div className="flex items-start gap-3.5">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-amber-500/20 text-amber-600 dark:text-amber-300">
              <ClockIcon className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <p className="text-sm font-bold text-amber-700 dark:text-amber-200">
                Approval Pending
              </p>
              <p className="mt-1 text-xs leading-relaxed text-slate-400">
                For aviation operational security, all new Meteorologist and Flight Crew accounts must be verified and activated by an Administrator before console access is granted.
              </p>
            </div>
          </div>
        </div>

        {pendingUser && (
          <div className="rounded-xl border border-line bg-panel p-4 space-y-3">
            <div className="flex items-center justify-between border-b border-line/70 pb-2.5">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Submitted Credentials
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-amber-700 dark:text-amber-300">
                <ClockIcon className="h-3 w-3" />
                Pending Approval
              </span>
            </div>

            <dl className="grid grid-cols-2 gap-3 text-xs">
              <div>
                <dt className="text-slate-500">
                  {pendingUser.role === 'pilot' ? 'Licence Number' : 'Met Officer ID'}
                </dt>
                <dd className="mt-0.5 font-mono font-bold text-white">{pendingUser.username}</dd>
              </div>
              <div>
                <dt className="text-slate-500">Role</dt>
                <dd className="mt-0.5 font-semibold text-slate-200">{roleLabel}</dd>
              </div>
              <div>
                <dt className="text-slate-500">Full Name</dt>
                <dd className="mt-0.5 font-medium text-slate-200">{pendingUser.name}</dd>
              </div>
              {pendingUser.organisation && (
                <div>
                  <dt className="text-slate-500">Organisation</dt>
                  <dd className="mt-0.5 font-medium text-slate-200">{pendingUser.organisation}</dd>
                </div>
              )}
              {pendingUser.email && (
                <div className="col-span-2">
                  <dt className="text-slate-500">Official Email</dt>
                  <dd className="mt-0.5 font-medium text-slate-200">{pendingUser.email}</dd>
                </div>
              )}
            </dl>
          </div>
        )}

        <div className="flex items-start gap-2.5 rounded-lg border border-line/70 bg-ink/50 px-3.5 py-3 text-xs text-slate-400">
          <ShieldCheckIcon className="mt-0.5 h-4 w-4 shrink-0 text-emerald-500" aria-hidden="true" />
          <p>
            Once the Department of Meteorology Administrator approves your account, simply return to the Sign In page using your registered ID and password.
          </p>
        </div>

        <Link
          to="/sign-in"
          className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-accent px-4 py-3 text-sm font-bold text-[#0f172a] transition-colors hover:bg-sky-400 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent-soft"
        >
          <LogInIcon className="h-4 w-4" aria-hidden="true" />
          Back to Sign In
        </Link>
      </div>
    </AuthShell>
  );
}
