import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  CheckCheckIcon,
  CheckIcon,
  ChevronLeftIcon,
  LockIcon,
  MessageSquareIcon,
  PlaneIcon,
  RadioIcon,
  SendIcon,
  ShieldIcon,
  UsersIcon,
  XIcon
} from 'lucide-react';
import { useAuth } from '../../contexts/AuthContext';
import {
  usePresenceChat,
  type ChatThreadSummary,
  type DutyStatus
} from '../../contexts/PresenceChatContext';

function formatUtcHm(iso: string | null): string {
  if (!iso) return '';
  const d = new Date(iso.endsWith('Z') ? iso : `${iso}Z`);
  if (isNaN(d.getTime())) return '';
  const hh = String(d.getUTCHours()).padStart(2, '0');
  const mm = String(d.getUTCMinutes()).padStart(2, '0');
  return `${hh}:${mm} UTC`;
}

function StatusDot({ status, pulse = false }: { status: DutyStatus; pulse?: boolean }) {
  if (status === 'on_duty') {
    return (
      <span className="relative flex h-2.5 w-2.5 shrink-0">
        {pulse && (
          <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
        )}
        <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-emerald-500" />
      </span>
    );
  }
  if (status === 'away') {
    return <span className="inline-flex h-2.5 w-2.5 shrink-0 rounded-full bg-amber-400" />;
  }
  return <span className="inline-flex h-2.5 w-2.5 shrink-0 rounded-full bg-slate-500" />;
}

export function DutyChatDock() {
  const { user } = useAuth();
  const {
    wsConnected,
    myDutyStatus,
    onlineOfficers,
    allOfficers,
    onlineAdmins,
    threads,
    unreadTotal,
    activeThreadId,
    messagesByThread,
    setActiveThreadId,
    loadMessages,
    openOrCreateThread,
    sendMessage,
    markThreadRead
  } = usePresenceChat();

  const [open, setOpen] = useState(false);
  const [forecasterTab, setForecasterTab] = useState<'pilots' | 'admin'>('pilots');
  const [flightTag, setFlightTag] = useState('');
  const [draft, setDraft] = useState('');
  const [sending, setSending] = useState(false);
  const [chatError, setChatError] = useState('');
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const activeThread: ChatThreadSummary | null = useMemo(
    () => threads.find((t) => t.id === activeThreadId) || null,
    [threads, activeThreadId]
  );

  const activeMessages = activeThreadId !== null ? messagesByThread[activeThreadId] || [] : [];

  useEffect(() => {
    if (open && activeThreadId !== null) {
      loadMessages(activeThreadId);
      markThreadRead(activeThreadId);
    }
  }, [open, activeThreadId, loadMessages, markThreadRead]);

  useEffect(() => {
    if (open && activeThreadId !== null) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [open, activeThreadId, activeMessages.length]);

  if (!user) return null;

  const role = user.role;
  const onDutyOfficers = onlineOfficers.filter((o) => o.duty_status === 'on_duty');
  const pilotThreads = threads.filter((t) => t.thread_type === 'pilot_met');
  const adminThreads = threads.filter((t) => t.thread_type === 'met_admin');
  const pilotUnread = pilotThreads.reduce((s, t) => s + t.unread_count, 0);
  const adminUnread = adminThreads.reduce((s, t) => s + t.unread_count, 0);

  const sortedOfficersForAdmin = [...allOfficers].sort((a, b) => {
    if (a.is_online !== b.is_online) return a.is_online ? -1 : 1;
    return a.name.localeCompare(b.name);
  });

  const handleClose = () => {
    setOpen(false);
    setActiveThreadId(null);
    setChatError('');
  };

  const handleOpenThread = async (thread: ChatThreadSummary) => {
    setChatError('');
    setActiveThreadId(thread.id);
    await loadMessages(thread.id);
    await markThreadRead(thread.id);
  };

  const handleStartPilotThread = async (officerId: number | null) => {
    setChatError('');
    try {
      const t = await openOrCreateThread({
        thread_type: 'pilot_met',
        target_user_id: officerId,
        flight_no: flightTag.trim() || undefined
      });
      await markThreadRead(t.id);
    } catch (err: any) {
      setChatError(err.response?.data?.detail || 'Could not open conversation.');
    }
  };

  const handleStartMetAdminThread = async (officerId?: number) => {
    setChatError('');
    try {
      const t = await openOrCreateThread({
        thread_type: 'met_admin',
        target_user_id: officerId
      });
      await markThreadRead(t.id);
    } catch (err: any) {
      setChatError(err.response?.data?.detail || 'Could not open support conversation.');
    }
  };

  const handleSend = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (activeThreadId === null || !draft.trim() || sending) return;
    setSending(true);
    setChatError('');
    try {
      await sendMessage(activeThreadId, draft.trim());
      setDraft('');
    } catch (err: any) {
      setChatError(err.response?.data?.detail || 'Failed to send message.');
    } finally {
      setSending(false);
    }
  };

  // Collapsed Floating Active Duty Dock Button
  if (!open) {
    let pillStatus: DutyStatus = 'offline';
    let pillTitle = 'Operational Comms';
    let pillSubtitle = '';

    if (role === 'pilot') {
      if (onDutyOfficers.length > 0) {
        pillStatus = 'on_duty';
        pillTitle =
          onDutyOfficers.length === 1
            ? onDutyOfficers[0].name
            : `${onDutyOfficers.length} Met Officers On Duty`;
        pillSubtitle =
          onDutyOfficers.length === 1
            ? `On Duty · ${onDutyOfficers[0].username}`
            : 'VCBI Met Duty Desk Active';
      } else if (onlineOfficers.length > 0) {
        pillStatus = 'away';
        pillTitle = 'Met Desk Away';
        pillSubtitle = 'Tap to message VCBI Met Desk';
      } else {
        pillStatus = 'offline';
        pillTitle = 'Met Desk Offline';
        pillSubtitle = 'Leave a message for Duty Officer';
      }
    } else if (role === 'forecaster') {
      pillStatus = myDutyStatus;
      pillTitle = 'Duty Desk Comms';
      pillSubtitle =
        unreadTotal > 0
          ? `${unreadTotal} unread message${unreadTotal > 1 ? 's' : ''}`
          : `${myDutyStatus === 'away' ? 'Away' : 'On Duty'} · Pilots & Admin`;
    } else {
      pillStatus = onlineOfficers.length > 0 ? 'on_duty' : 'offline';
      pillTitle = 'Met Officer Comms';
      pillSubtitle =
        unreadTotal > 0
          ? `${unreadTotal} unread from Met Officers`
          : `${onlineOfficers.length} Met Officer${onlineOfficers.length === 1 ? '' : 's'} online`;
    }

    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="fixed bottom-5 right-5 z-40 flex items-center gap-3 rounded-2xl border border-line-strong bg-panel px-4 py-3 text-left shadow-2xl transition-all hover:border-accent hover:-translate-y-0.5 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        aria-label="Open Operational Messaging Dock"
      >
        <div className="relative flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-inset border border-line">
          <MessageSquareIcon className="h-4 w-4 text-accent-soft" />
          <span className="absolute -right-0.5 -top-0.5">
            <StatusDot status={pillStatus} pulse={pillStatus === 'on_duty'} />
          </span>
        </div>
        <div className="min-w-0">
          <p className="truncate text-xs font-bold text-white max-w-[190px]">{pillTitle}</p>
          <p className="truncate text-[11px] text-slate-400 max-w-[190px]">{pillSubtitle}</p>
        </div>
        {unreadTotal > 0 && (
          <span className="ml-1 flex h-5 min-w-[20px] items-center justify-center rounded-full bg-rose-600 px-1.5 text-[11px] font-bold text-[#ffffff]">
            {unreadTotal > 99 ? '99+' : unreadTotal}
          </span>
        )}
      </button>
    );
  }

  return (
    <aside
      aria-label="Operational Messaging Dock"
      className="fixed bottom-4 right-4 z-40 flex h-[560px] max-h-[82vh] w-[calc(100vw-2rem)] sm:w-[400px] flex-col overflow-hidden rounded-2xl border border-line-strong bg-panel shadow-2xl"
    >
      {/* Header */}
      <div className="flex items-center justify-between gap-2 border-b border-line bg-panelDeep px-4 py-3">
        {activeThread ? (
          <div className="flex min-w-0 items-center gap-2.5">
            <button
              type="button"
              onClick={() => {
                setActiveThreadId(null);
                setChatError('');
              }}
              className="rounded-lg p-1 text-slate-400 hover:bg-inset hover:text-white transition-colors"
              aria-label="Back to conversations"
            >
              <ChevronLeftIcon className="h-4 w-4" />
            </button>
            <StatusDot
              status={activeThread.counterpart_status}
              pulse={activeThread.counterpart_status === 'on_duty'}
            />
            <div className="min-w-0">
              <p className="truncate text-xs font-bold text-white">
                {activeThread.counterpart_name}
              </p>
              <p className="truncate text-[10px] font-mono text-slate-400">
                {activeThread.counterpart_username}
                {activeThread.flight_no ? ` · ${activeThread.flight_no}` : ''}
              </p>
            </div>
          </div>
        ) : (
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-inset border border-line">
              <RadioIcon className="h-4 w-4 text-accent-soft" />
            </div>
            <div className="min-w-0">
              <h2 className="truncate text-xs font-bold text-white">
                {role === 'pilot'
                  ? 'VCBI Met Duty Desk'
                  : role === 'forecaster'
                    ? 'Duty Desk Comms'
                    : 'Met Officer Support Comms'}
              </h2>
              <p className="flex items-center gap-1.5 text-[10px] text-slate-400">
                <span
                  className={`inline-block h-1.5 w-1.5 rounded-full ${
                    wsConnected ? 'bg-emerald-500' : 'bg-amber-400'
                  }`}
                />
                {wsConnected ? 'Real-time connected' : 'Auto-sync active (10s)'}
              </p>
            </div>
          </div>
        )}

        <button
          type="button"
          onClick={handleClose}
          className="rounded-lg p-1.5 text-slate-400 hover:bg-inset hover:text-white transition-colors"
          aria-label="Minimize messaging dock"
        >
          <XIcon className="h-4 w-4" />
        </button>
      </div>

      {/* Forecaster 2-tab switcher (Pilots | Admin Support) */}
      {!activeThread && role === 'forecaster' && (
        <div className="grid grid-cols-2 border-b border-line bg-inset/50 p-1 gap-1">
          <button
            type="button"
            onClick={() => setForecasterTab('pilots')}
            className={`flex items-center justify-center gap-1.5 rounded-lg py-2 text-xs font-semibold transition-colors ${
              forecasterTab === 'pilots'
                ? 'bg-panel text-white shadow-sm border border-line'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <PlaneIcon className="h-3.5 w-3.5" />
            Pilots
            {pilotUnread > 0 && (
              <span className="rounded-full bg-rose-600 px-1.5 py-0.2 text-[10px] font-bold text-[#ffffff]">
                {pilotUnread}
              </span>
            )}
          </button>
          <button
            type="button"
            onClick={() => setForecasterTab('admin')}
            className={`flex items-center justify-center gap-1.5 rounded-lg py-2 text-xs font-semibold transition-colors ${
              forecasterTab === 'admin'
                ? 'bg-panel text-white shadow-sm border border-line'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <ShieldIcon className="h-3.5 w-3.5" />
            Admin Support
            {adminUnread > 0 && (
              <span className="rounded-full bg-rose-600 px-1.5 py-0.2 text-[10px] font-bold text-[#ffffff]">
                {adminUnread}
              </span>
            )}
          </button>
        </div>
      )}

      {/* Body: Either Thread Chat View OR Inbox/Launcher View */}
      {activeThread ? (
        <>
          <div className="flex items-center gap-1.5 border-b border-line/60 bg-inset/60 px-4 py-1.5 text-[10px] text-slate-400">
            <LockIcon className="h-3 w-3 shrink-0 text-emerald-500" />
            <span className="truncate">
              {activeThread.thread_type === 'met_admin'
                ? 'Private channel · Met Officer ↔ System Admin only'
                : activeThread.is_duty_desk
                  ? 'Private to you & VCBI Met Duty Desk (shift-handover enabled)'
                  : `Private to you & ${activeThread.counterpart_name}`}
            </span>
          </div>

          <div className="flex-1 overflow-y-auto space-y-3 p-4 bg-ink/40">
            {activeMessages.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center text-center px-6">
                <MessageSquareIcon className="h-8 w-8 text-slate-500 mb-2" />
                <p className="text-xs font-semibold text-slate-300">No messages yet</p>
                <p className="mt-1 text-[11px] text-slate-500">
                  Send a message below. All timestamps are recorded in UTC.
                </p>
              </div>
            ) : (
              activeMessages.map((m) => {
                const isMine =
                  m.sender_username.toLowerCase() === (user.reference || '').toLowerCase();
                return (
                  <div
                    key={m.id}
                    className={`flex flex-col ${isMine ? 'items-end' : 'items-start'}`}
                  >
                    {!isMine && (
                      <span className="mb-1 text-[10px] font-semibold text-slate-400">
                        {m.sender_name}{' '}
                        <span className="font-mono text-slate-500">({m.sender_username})</span>
                      </span>
                    )}
                    <div
                      className={`max-w-[84%] rounded-2xl px-3.5 py-2 text-xs leading-relaxed whitespace-pre-wrap break-words ${
                        isMine
                          ? 'bg-accent text-[#0f172a] font-medium rounded-br-sm'
                          : 'bg-inset text-slate-100 border border-line rounded-bl-sm'
                      }`}
                    >
                      {m.body}
                    </div>
                    <div className="mt-1 flex items-center gap-1 text-[10px] font-mono text-slate-500">
                      <span>{formatUtcHm(m.created_at_utc)}</span>
                      {isMine &&
                        (m.is_read ? (
                          <CheckCheckIcon className="h-3 w-3 text-emerald-500" />
                        ) : (
                          <CheckIcon className="h-3 w-3 text-slate-500" />
                        ))}
                    </div>
                  </div>
                );
              })
            )}
            <div ref={messagesEndRef} />
          </div>

          {chatError && (
            <div className="border-t border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-[11px] text-amber-700 dark:text-amber-300">
              {chatError}
            </div>
          )}

          <form
            onSubmit={handleSend}
            className="flex items-end gap-2 border-t border-line bg-panelDeep p-3"
          >
            <div className="flex-1">
              <textarea
                rows={1}
                maxLength={1000}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    handleSend();
                  }
                }}
                placeholder="Type an operational message..."
                className="w-full resize-none rounded-xl border border-line bg-ink px-3 py-2 text-xs text-slate-100 outline-none focus:border-accent placeholder:text-slate-500 max-h-24"
              />
              {draft.length > 800 && (
                <p className="mt-0.5 text-right text-[10px] text-slate-500">
                  {draft.length}/1000
                </p>
              )}
            </div>
            <button
              type="submit"
              disabled={!draft.trim() || sending}
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-accent text-[#0f172a] transition-colors hover:bg-sky-400 disabled:opacity-40"
              aria-label="Send message"
            >
              <SendIcon className="h-4 w-4" />
            </button>
          </form>
        </>
      ) : (
        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {chatError && (
            <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-700 dark:text-amber-300">
              {chatError}
            </div>
          )}

          {/* PILOT LAUNCHER */}
          {role === 'pilot' && (
            <>
              <div className="space-y-2.5">
                <div className="flex items-center justify-between">
                  <p className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                    Active Met Officers ({onlineOfficers.length} Online)
                  </p>
                  <input
                    type="text"
                    value={flightTag}
                    onChange={(e) => setFlightTag(e.target.value.toUpperCase())}
                    placeholder="Flight # (opt)"
                    maxLength={12}
                    className="w-24 rounded-md border border-line bg-ink px-2 py-1 text-[11px] font-mono uppercase text-slate-200 outline-none focus:border-accent placeholder:normal-case placeholder:font-sans placeholder:text-slate-500"
                  />
                </div>

                <button
                  type="button"
                  onClick={() => handleStartPilotThread(null)}
                  className="flex w-full items-center justify-between rounded-xl border border-accent/50 bg-accent/10 px-3.5 py-2.5 text-left transition-colors hover:bg-accent/20"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <StatusDot
                      status={onDutyOfficers.length > 0 ? 'on_duty' : onlineOfficers.length > 0 ? 'away' : 'offline'}
                      pulse={onDutyOfficers.length > 0}
                    />
                    <div className="min-w-0">
                      <p className="text-xs font-bold text-white">VCBI Met Duty Desk</p>
                      <p className="text-[11px] text-slate-400 truncate">
                        {onDutyOfficers.length > 0
                          ? `${onDutyOfficers.length} on-duty officer${onDutyOfficers.length > 1 ? 's' : ''} available`
                          : 'Leave a message for next on-duty officer'}
                      </p>
                    </div>
                  </div>
                  <span className="text-[11px] font-semibold text-accent-soft shrink-0">Chat →</span>
                </button>

                {onlineOfficers.length > 0 ? (
                  <div className="space-y-1.5">
                    {onlineOfficers.map((officer) => (
                      <button
                        key={officer.id}
                        type="button"
                        onClick={() => handleStartPilotThread(officer.id)}
                        className="flex w-full items-center justify-between rounded-xl border border-line bg-ink/50 px-3 py-2 text-left transition-colors hover:border-accent hover:bg-inset"
                      >
                        <div className="flex items-center gap-2.5 min-w-0">
                          <StatusDot status={officer.duty_status} pulse={officer.duty_status === 'on_duty'} />
                          <div className="min-w-0">
                            <p className="truncate text-xs font-semibold text-white">
                              {officer.name}
                            </p>
                            <p className="truncate text-[10px] font-mono text-slate-400">
                              {officer.username} ·{' '}
                              {officer.duty_status === 'on_duty' ? 'On Duty' : 'Away'}
                            </p>
                          </div>
                        </div>
                        <span className="text-[11px] font-semibold text-sky-600 dark:text-sky-400 shrink-0">
                          Message
                        </span>
                      </button>
                    ))}
                  </div>
                ) : (
                  <p className="rounded-lg border border-line/60 bg-ink/40 px-3 py-2 text-[11px] text-slate-400">
                    No individual Met Officers are currently online. Use <strong>VCBI Met Duty Desk</strong> above to leave a priority message.
                  </p>
                )}
              </div>

              <div className="space-y-2 border-t border-line/70 pt-3">
                <p className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                  Your Private Conversations
                </p>
                {pilotThreads.length === 0 ? (
                  <p className="py-4 text-center text-xs text-slate-500">
                    No conversations yet. Select an on-duty officer above.
                  </p>
                ) : (
                  <div className="space-y-1.5">
                    {pilotThreads.map((t) => (
                      <ThreadRow key={t.id} thread={t} onClick={() => handleOpenThread(t)} />
                    ))}
                  </div>
                )}
              </div>
            </>
          )}

          {/* FORECASTER: PILOTS TAB */}
          {role === 'forecaster' && forecasterTab === 'pilots' && (
            <div className="space-y-2">
              <p className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                Pilot Inquiries ({pilotThreads.length})
              </p>
              {pilotThreads.length === 0 ? (
                <div className="rounded-xl border border-line/60 bg-ink/40 p-6 text-center">
                  <PlaneIcon className="mx-auto h-6 w-6 text-slate-500 mb-2" />
                  <p className="text-xs font-semibold text-slate-300">No pilot messages yet</p>
                  <p className="mt-1 text-[11px] text-slate-500">
                    Pilots see you as <strong className="text-emerald-500">On Duty</strong> and can message you here in real time.
                  </p>
                </div>
              ) : (
                <div className="space-y-1.5">
                  {pilotThreads.map((t) => (
                    <ThreadRow key={t.id} thread={t} onClick={() => handleOpenThread(t)} />
                  ))}
                </div>
              )}
            </div>
          )}

          {/* FORECASTER: ADMIN SUPPORT TAB */}
          {role === 'forecaster' && forecasterTab === 'admin' && (
            <div className="space-y-3">
              <div className="rounded-xl border border-line bg-ink/50 p-3.5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <StatusDot
                      status={onlineAdmins.length > 0 ? 'on_duty' : 'offline'}
                      pulse={onlineAdmins.length > 0}
                    />
                    <span className="text-xs font-bold text-white">System Administration</span>
                  </div>
                  <span className="text-[10px] font-semibold text-slate-400">
                    {onlineAdmins.length > 0
                      ? `${onlineAdmins.length} Admin Online`
                      : 'Offline · Leave message'}
                  </span>
                </div>
                <p className="mt-1.5 text-[11px] text-slate-400">
                  Private escalation channel for flight schedules, route alternatives, or account requests.
                </p>
                <button
                  type="button"
                  onClick={() => handleStartMetAdminThread()}
                  className="mt-3 w-full rounded-lg bg-accent py-2 text-xs font-bold text-[#0f172a] transition-colors hover:bg-sky-400"
                >
                  {adminThreads.length > 0 ? 'Open Admin Support Chat' : 'Message System Admin'}
                </button>
              </div>

              {adminThreads.length > 0 && (
                <div className="space-y-1.5">
                  {adminThreads.map((t) => (
                    <ThreadRow key={t.id} thread={t} onClick={() => handleOpenThread(t)} />
                  ))}
                </div>
              )}
            </div>
          )}

          {/* ADMIN VIEW */}
          {role === 'admin' && (
            <>
              <div className="space-y-2">
                <p className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-slate-400">
                  <UsersIcon className="h-3.5 w-3.5" />
                  Met Officers ({onlineOfficers.length} Online / {allOfficers.length} Total)
                </p>
                <div className="max-h-44 overflow-y-auto space-y-1.5 pr-1">
                  {sortedOfficersForAdmin.map((officer) => (
                    <button
                      key={officer.id}
                      type="button"
                      onClick={() => handleStartMetAdminThread(officer.id)}
                      className="flex w-full items-center justify-between rounded-xl border border-line bg-ink/50 px-3 py-2 text-left transition-colors hover:border-accent hover:bg-inset"
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        <StatusDot
                          status={officer.duty_status}
                          pulse={officer.duty_status === 'on_duty'}
                        />
                        <div className="min-w-0">
                          <p className="truncate text-xs font-semibold text-white">
                            {officer.name}
                          </p>
                          <p className="truncate text-[10px] font-mono text-slate-400">
                            {officer.username} ·{' '}
                            {officer.duty_status === 'on_duty'
                              ? 'On Duty'
                              : officer.duty_status === 'away'
                                ? 'Away'
                                : 'Offline'}
                          </p>
                        </div>
                      </div>
                      <span className="text-[11px] font-semibold text-sky-600 dark:text-sky-400 shrink-0">
                        Chat
                      </span>
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-2 border-t border-line/70 pt-3">
                <p className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                  Met Officer Messages ({adminThreads.length})
                </p>
                {adminThreads.length === 0 ? (
                  <p className="py-4 text-center text-xs text-slate-500">
                    No messages from Met Officers yet.
                  </p>
                ) : (
                  <div className="space-y-1.5">
                    {adminThreads.map((t) => (
                      <ThreadRow key={t.id} thread={t} onClick={() => handleOpenThread(t)} />
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      )}
    </aside>
  );
}

function ThreadRow({
  thread,
  onClick
}: {
  thread: ChatThreadSummary;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex w-full items-start justify-between gap-2 rounded-xl border border-line/70 bg-ink/50 px-3 py-2.5 text-left transition-colors hover:border-accent hover:bg-inset"
    >
      <div className="flex min-w-0 items-start gap-2.5">
        <div className="mt-1">
          <StatusDot
            status={thread.counterpart_status}
            pulse={thread.counterpart_status === 'on_duty'}
          />
        </div>
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <p className="truncate text-xs font-bold text-white">{thread.counterpart_name}</p>
            {thread.flight_no && (
              <span className="rounded bg-sky-100 px-1.5 py-0.5 text-[10px] font-mono font-semibold text-sky-700 dark:bg-slate-800 dark:text-sky-300">
                {thread.flight_no}
              </span>
            )}
            {thread.is_duty_desk && (
              <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800 dark:bg-amber-900/40 dark:text-amber-300">
                Desk
              </span>
            )}
          </div>
          <p className="mt-0.5 truncate text-[11px] text-slate-400 max-w-[235px]">
            {thread.last_message || 'Click to open conversation'}
          </p>
        </div>
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1">
        <span className="text-[10px] font-mono text-slate-500">
          {formatUtcHm(thread.last_message_at_utc)}
        </span>
        {thread.unread_count > 0 && (
          <span className="flex h-4 min-w-[16px] items-center justify-center rounded-full bg-rose-600 px-1 text-[10px] font-bold text-[#ffffff]">
            {thread.unread_count}
          </span>
        )}
      </div>
    </button>
  );
}
