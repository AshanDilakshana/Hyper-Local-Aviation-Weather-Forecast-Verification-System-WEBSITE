import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import axios from 'axios';
import { API_BASE, getWsUrl } from '../config/api';
import { useAuth } from './AuthContext';

export type DutyStatus = 'on_duty' | 'away' | 'offline';

export interface PresenceUser {
  id: number;
  username: string;
  name: string;
  role: string;
  station: string | null;
  organisation: string | null;
  is_online: boolean;
  duty_status: DutyStatus;
  last_seen_utc: string | null;
}

export interface ChatThreadSummary {
  id: number;
  thread_type: 'pilot_met' | 'met_admin';
  initiator_id: number;
  assigned_officer_id: number | null;
  is_duty_desk: boolean;
  flight_no: string | null;
  status: string;
  counterpart_name: string;
  counterpart_username: string;
  counterpart_role: string;
  counterpart_online: boolean;
  counterpart_status: DutyStatus;
  unread_count: number;
  last_message: string;
  last_message_at_utc: string | null;
  updated_at_utc: string | null;
}

export interface ChatMessageItem {
  id: number;
  thread_id: number;
  sender_id: number;
  sender_name: string;
  sender_username: string;
  sender_role: string;
  body: string;
  is_read: boolean;
  created_at_utc: string | null;
}

interface PresenceChatContextValue {
  wsConnected: boolean;
  myDutyStatus: DutyStatus;
  onlineOfficers: PresenceUser[];
  allOfficers: PresenceUser[];
  onlineAdmins: PresenceUser[];
  allAdmins: PresenceUser[];
  threads: ChatThreadSummary[];
  unreadTotal: number;
  activeThreadId: number | null;
  messagesByThread: Record<number, ChatMessageItem[]>;
  setActiveThreadId: (id: number | null) => void;
  setDutyStatus: (status: 'on_duty' | 'away') => Promise<void>;
  refreshPresence: () => Promise<void>;
  refreshThreads: () => Promise<void>;
  loadMessages: (threadId: number) => Promise<void>;
  openOrCreateThread: (opts: {
    thread_type?: 'pilot_met' | 'met_admin';
    target_user_id?: number | null;
    flight_no?: string;
  }) => Promise<ChatThreadSummary>;
  sendMessage: (threadId: number, body: string) => Promise<ChatMessageItem>;
  markThreadRead: (threadId: number) => Promise<void>;
}

const PresenceChatContext = createContext<PresenceChatContextValue | null>(null);

function authHeaders() {
  const token = localStorage.getItem('aviation_auth_token');
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export function PresenceChatProvider({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  const [wsConnected, setWsConnected] = useState(false);
  const [myDutyStatus, setMyDutyStatus] = useState<DutyStatus>('on_duty');
  const [onlineOfficers, setOnlineOfficers] = useState<PresenceUser[]>([]);
  const [allOfficers, setAllOfficers] = useState<PresenceUser[]>([]);
  const [onlineAdmins, setOnlineAdmins] = useState<PresenceUser[]>([]);
  const [allAdmins, setAllAdmins] = useState<PresenceUser[]>([]);
  const [threads, setThreads] = useState<ChatThreadSummary[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<number | null>(null);
  const [messagesByThread, setMessagesByThread] = useState<Record<number, ChatMessageItem[]>>({});

  const activeThreadRef = useRef<number | null>(null);
  activeThreadRef.current = activeThreadId;

  const dutyStatusRef = useRef<DutyStatus>('on_duty');
  dutyStatusRef.current = myDutyStatus;

  const refreshPresence = useCallback(async () => {
    const token = localStorage.getItem('aviation_auth_token');
    if (!token) return;
    try {
      const res = await axios.get(`${API_BASE}/chat/presence`, { headers: authHeaders() });
      setOnlineOfficers(res.data.online_officers || []);
      setAllOfficers(res.data.all_officers || []);
      setOnlineAdmins(res.data.online_admins || []);
      setAllAdmins(res.data.all_admins || []);
      if (res.data.my_duty_status && res.data.my_duty_status !== 'offline') {
        setMyDutyStatus(res.data.my_duty_status);
      }
    } catch {
      // Ignore transient network errors
    }
  }, []);

  const refreshThreads = useCallback(async () => {
    const token = localStorage.getItem('aviation_auth_token');
    if (!token) return;
    try {
      const res = await axios.get(`${API_BASE}/chat/threads`, { headers: authHeaders() });
      setThreads(res.data || []);
    } catch {
      // Ignore transient network errors
    }
  }, []);

  const loadMessages = useCallback(async (threadId: number) => {
    const token = localStorage.getItem('aviation_auth_token');
    if (!token) return;
    try {
      const res = await axios.get(`${API_BASE}/chat/threads/${threadId}/messages`, {
        headers: authHeaders()
      });
      setMessagesByThread((prev) => ({ ...prev, [threadId]: res.data || [] }));
    } catch {
      // Ignore transient errors
    }
  }, []);

  const markThreadRead = useCallback(async (threadId: number) => {
    const token = localStorage.getItem('aviation_auth_token');
    if (!token) return;
    try {
      await axios.post(`${API_BASE}/chat/threads/${threadId}/read`, {}, { headers: authHeaders() });
      setThreads((prev) =>
        prev.map((t) => (t.id === threadId ? { ...t, unread_count: 0 } : t))
      );
    } catch {
      // Ignore transient errors
    }
  }, []);

  const setDutyStatus = useCallback(
    async (status: 'on_duty' | 'away') => {
      setMyDutyStatus(status);
      try {
        await axios.post(
          `${API_BASE}/chat/status`,
          { duty_status: status },
          { headers: authHeaders() }
        );
        await refreshPresence();
      } catch {
        // Ignore transient errors
      }
    },
    [refreshPresence]
  );

  const openOrCreateThread = useCallback(
    async (opts: {
      thread_type?: 'pilot_met' | 'met_admin';
      target_user_id?: number | null;
      flight_no?: string;
    }) => {
      const res = await axios.post(`${API_BASE}/chat/threads`, opts, {
        headers: authHeaders()
      });
      const thread: ChatThreadSummary = res.data;
      setThreads((prev) => {
        const exists = prev.some((t) => t.id === thread.id);
        return exists
          ? prev.map((t) => (t.id === thread.id ? thread : t))
          : [thread, ...prev];
      });
      setActiveThreadId(thread.id);
      await loadMessages(thread.id);
      return thread;
    },
    [loadMessages]
  );

  const sendMessage = useCallback(async (threadId: number, body: string) => {
    const res = await axios.post(
      `${API_BASE}/chat/threads/${threadId}/messages`,
      { body },
      { headers: authHeaders() }
    );
    const created: ChatMessageItem = res.data;
    setMessagesByThread((prev) => {
      const list = prev[threadId] || [];
      if (list.some((m) => m.id === created.id)) return prev;
      return { ...prev, [threadId]: [...list, created] };
    });
    setThreads((prev) =>
      prev
        .map((t) =>
          t.id === threadId
            ? {
                ...t,
                last_message: created.body,
                last_message_at_utc: created.created_at_utc,
                updated_at_utc: created.created_at_utc
              }
            : t
        )
        .sort((a, b) =>
          (b.updated_at_utc || '').localeCompare(a.updated_at_utc || '')
        )
    );
    return created;
  }, []);

  // 1. Heartbeat every 30s + sendBeacon offline on tab close
  useEffect(() => {
    if (!user) return;
    const sendHeartbeat = () => {
      const token = localStorage.getItem('aviation_auth_token');
      if (!token) return;
      const desired = dutyStatusRef.current === 'away' ? 'away' : 'on_duty';
      axios
        .post(`${API_BASE}/chat/heartbeat`, { duty_status: desired }, { headers: authHeaders() })
        .catch(() => {});
    };

    sendHeartbeat();
    refreshPresence();
    refreshThreads();

    const hbTimer = window.setInterval(sendHeartbeat, 30000);

    const handleUnload = () => {
      const token = localStorage.getItem('aviation_auth_token');
      if (token && navigator.sendBeacon) {
        navigator.sendBeacon(`${API_BASE}/chat/offline?token=${encodeURIComponent(token)}`);
      }
    };
    window.addEventListener('beforeunload', handleUnload);

    return () => {
      window.clearInterval(hbTimer);
      window.removeEventListener('beforeunload', handleUnload);
    };
  }, [user, refreshPresence, refreshThreads]);

  // 2. Hybrid WebSocket + 10s polling fallback
  useEffect(() => {
    if (!user) return;
    let ws: WebSocket | null = null;
    let closedByCleanup = false;
    let reconnectTimer: number | null = null;
    let wsPingTimer: number | null = null;
    let reconnectDelay = 2000;

    const connect = () => {
      const token = localStorage.getItem('aviation_auth_token');
      if (!token || closedByCleanup) return;
      try {
        const url = getWsUrl(`/ws/chat?token=${encodeURIComponent(token)}`);
        ws = new WebSocket(url);

        ws.onopen = () => {
          setWsConnected(true);
          reconnectDelay = 2000;
          refreshPresence();
          refreshThreads();
          wsPingTimer = window.setInterval(() => {
            if (ws && ws.readyState === WebSocket.OPEN) {
              ws.send(JSON.stringify({ type: 'ping' }));
            }
          }, 25000);
        };

        ws.onmessage = (event) => {
          try {
            const data = JSON.parse(event.data);
            if (data.type === 'presence_update') {
              refreshPresence();
              refreshThreads();
            } else if (data.type === 'new_message' && data.message) {
              const msg: ChatMessageItem = data.message;
              setMessagesByThread((prev) => {
                const list = prev[msg.thread_id] || [];
                if (list.some((m) => m.id === msg.id)) return prev;
                return { ...prev, [msg.thread_id]: [...list, msg] };
              });
              refreshThreads();
              if (activeThreadRef.current === msg.thread_id) {
                markThreadRead(msg.thread_id);
              }
            } else if (data.type === 'messages_read' && data.thread_id) {
              setMessagesByThread((prev) => {
                const list = prev[data.thread_id];
                if (!list) return prev;
                return {
                  ...prev,
                  [data.thread_id]: list.map((m) =>
                    m.sender_id !== data.reader_id ? { ...m, is_read: true } : m
                  )
                };
              });
            }
          } catch {
            // Ignore malformed WS payloads
          }
        };

        ws.onclose = () => {
          setWsConnected(false);
          if (wsPingTimer) {
            window.clearInterval(wsPingTimer);
            wsPingTimer = null;
          }
          if (!closedByCleanup) {
            reconnectTimer = window.setTimeout(connect, reconnectDelay);
            reconnectDelay = Math.min(reconnectDelay * 1.5, 15000);
          }
        };

        ws.onerror = () => {
          ws?.close();
        };
      } catch {
        setWsConnected(false);
      }
    };

    connect();

    // Reliable 10s polling fallback (also keeps presence accurate if WS is temporarily offline)
    const fallbackTimer = window.setInterval(() => {
      refreshPresence();
      refreshThreads();
      if (activeThreadRef.current !== null) {
        loadMessages(activeThreadRef.current);
      }
    }, 10000);

    return () => {
      closedByCleanup = true;
      if (wsPingTimer) window.clearInterval(wsPingTimer);
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      window.clearInterval(fallbackTimer);
      ws?.close();
    };
  }, [user, refreshPresence, refreshThreads, loadMessages, markThreadRead]);

  const unreadTotal = useMemo(
    () => threads.reduce((acc, t) => acc + (t.unread_count || 0), 0),
    [threads]
  );

  const value = useMemo(
    () => ({
      wsConnected,
      myDutyStatus,
      onlineOfficers,
      allOfficers,
      onlineAdmins,
      allAdmins,
      threads,
      unreadTotal,
      activeThreadId,
      messagesByThread,
      setActiveThreadId,
      setDutyStatus,
      refreshPresence,
      refreshThreads,
      loadMessages,
      openOrCreateThread,
      sendMessage,
      markThreadRead
    }),
    [
      wsConnected,
      myDutyStatus,
      onlineOfficers,
      allOfficers,
      onlineAdmins,
      allAdmins,
      threads,
      unreadTotal,
      activeThreadId,
      messagesByThread,
      setDutyStatus,
      refreshPresence,
      refreshThreads,
      loadMessages,
      openOrCreateThread,
      sendMessage,
      markThreadRead
    ]
  );

  return <PresenceChatContext.Provider value={value}>{children}</PresenceChatContext.Provider>;
}

export function usePresenceChat(): PresenceChatContextValue {
  const ctx = useContext(PresenceChatContext);
  if (!ctx) {
    throw new Error('usePresenceChat must be used inside PresenceChatProvider');
  }
  return ctx;
}
