import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import axios from 'axios';
import { API_BASE } from '../config/api';
import type { AuthUser, Role } from '../types/auth';
import { roleMeta } from '../types/auth';

// Synchronously attach JWT Bearer token to all API requests (so initial mount fetches are authenticated)
axios.interceptors.request.use((config) => {
  const token = localStorage.getItem('aviation_auth_token');
  const url = config.url || '';
  const isOwnApi =
    url.startsWith('/') ||
    (API_BASE ? url.startsWith(API_BASE) : url.startsWith(window.location.origin));
  if (token && isOwnApi && config.headers) {
    if (!config.headers.Authorization) {
      config.headers.Authorization = `Bearer ${token}`;
    }
  }
  return config;
});

type SignInInput = {
  role: Role;
  name: string;
  reference: string;
  password?: string;
  email?: string;
  organisation?: string;
  station?: string;
};

export type PendingUserInfo = {
  username: string;
  name: string;
  role: Role;
  email?: string;
  organisation?: string;
  station?: string;
};

export type SignUpResult = {
  pendingApproval: boolean;
  user: PendingUserInfo;
};

type AuthContextValue = {
  user: AuthUser | null;
  signIn: (input: SignInInput) => Promise<AuthUser>;
  signUp: (input: SignInInput) => Promise<SignUpResult>;
  signOut: () => void;
  updateUser: (changes: Partial<AuthUser>) => Promise<void>;
  deactivateAccount: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

function toInitials(name: string): string {
  if (!name) return 'UNK';
  const parts = name.replace(/\b(capt\.?|first officer|fo)\b/gi, '').trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return 'MET';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(() => {
    try {
      const stored = localStorage.getItem('aviation_auth_user');
      return stored ? JSON.parse(stored) : null;
    } catch {
      return null;
    }
  });

  useEffect(() => {
    if (user) {
      localStorage.setItem('aviation_auth_user', JSON.stringify(user));
    } else {
      localStorage.removeItem('aviation_auth_user');
      localStorage.removeItem('aviation_auth_token');
    }
  }, [user]);

  // Auto-sign-out if backend rejects an expired/revoked JWT token with 401
  useEffect(() => {
    const interceptorId = axios.interceptors.response.use(
      (response) => response,
      (error) => {
        const status = error?.response?.status;
        const reqUrl = String(error?.config?.url || '');
        if (
          status === 401 &&
          !reqUrl.includes('/auth/login') &&
          !reqUrl.includes('/auth/register')
        ) {
          setUser(null);
        }
        return Promise.reject(error);
      }
    );
    return () => {
      axios.interceptors.response.eject(interceptorId);
    };
  }, []);

  const signIn = useCallback(async (input: SignInInput) => {
    try {
      const response = await axios.post(`${API_BASE}/auth/login`, {
        username: input.reference,
        password: input.password || '',
        role: input.role
      });

      const data = response.data.user;
      const token = response.data.access_token;

      localStorage.setItem('aviation_auth_token', token);

      const nextUser: AuthUser = {
        name: data.name,
        initials: toInitials(data.name),
        role: data.role as Role,
        title: roleMeta[data.role as Role].title,
        reference: data.username,
        email: data.email || '',
        phone: data.phone || '+94 11 225 2721',
        organisation: data.organisation || '',
        station: data.station || ''
      };

      setUser(nextUser);
      return nextUser;
    } catch (error: any) {
      if (error.response && error.response.data) {
        const detail = error.response.data.detail;
        if (detail && typeof detail === 'object' && detail.code === 'PENDING_APPROVAL') {
          const pendingErr: any = new Error(
            detail.message || 'Your account is waiting for Administrator approval.'
          );
          pendingErr.code = 'PENDING_APPROVAL';
          pendingErr.pendingUser = detail.user;
          throw pendingErr;
        }
        throw new Error(typeof detail === 'string' ? detail : 'Authentication failed');
      }
      throw new Error('Network error during login. Ensure the backend server is running.');
    }
  }, []);

  const signUp = useCallback(async (input: SignInInput): Promise<SignUpResult> => {
    try {
      const response = await axios.post(`${API_BASE}/auth/register`, {
        username: input.reference,
        password: input.password,
        role: input.role,
        name: input.name,
        email: input.email,
        organisation: input.organisation,
        station: input.station
      });
      const data = response.data;
      const pendingInfo: PendingUserInfo = {
        username: data.username || input.reference,
        name: data.name || input.name,
        role: (data.role || input.role) as Role,
        email: data.email || input.email || '',
        organisation: data.organisation || input.organisation || '',
        station: data.station || input.station || ''
      };
      if (data.approval_status === 'pending' || data.is_active === false) {
        return { pendingApproval: true, user: pendingInfo };
      }
      await signIn(input);
      return { pendingApproval: false, user: pendingInfo };
    } catch (error: any) {
      if (error.response && error.response.data) {
        const detail = error.response.data.detail;
        throw new Error(typeof detail === 'string' ? detail : 'Registration failed');
      }
      throw new Error('Network error during registration. Ensure the backend server is running.');
    }
  }, [signIn]);

  const signOut = useCallback(() => {
    const token = localStorage.getItem('aviation_auth_token');
    if (token) {
      const offlineUrl = `${API_BASE}/chat/offline?token=${encodeURIComponent(token)}`;
      if (typeof navigator !== 'undefined' && navigator.sendBeacon) {
        navigator.sendBeacon(offlineUrl);
      } else {
        axios.post(offlineUrl).catch(() => {});
      }
    }
    setUser(null);
  }, []);

  const updateUser = useCallback(async (changes: Partial<AuthUser>) => {
    const token = localStorage.getItem('aviation_auth_token');
    const safeChanges: Partial<AuthUser> = {};
    if (changes.name !== undefined) safeChanges.name = changes.name;
    if (changes.phone !== undefined) safeChanges.phone = changes.phone;
    if (changes.organisation !== undefined) safeChanges.organisation = changes.organisation;
    if (changes.station !== undefined) safeChanges.station = changes.station;

    await axios.put(`${API_BASE}/auth/profile`, safeChanges, {
      headers: {
        Authorization: `Bearer ${token}`
      }
    });
    setUser((current) => {
      if (!current) return current;
      const merged = { ...current, ...safeChanges };
      return { ...merged, initials: safeChanges.name ? toInitials(safeChanges.name) : merged.initials };
    });
  }, []);

  const deactivateAccount = useCallback(async () => {
    const token = localStorage.getItem('aviation_auth_token');
    await axios.post(`${API_BASE}/auth/deactivate`, {}, {
      headers: {
        Authorization: `Bearer ${token}`
      }
    });
    signOut();
  }, [signOut]);

  const value = useMemo(
    () => ({ user, signIn, signUp, signOut, updateUser, deactivateAccount }),
    [user, signIn, signUp, signOut, updateUser, deactivateAccount]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used inside an AuthProvider');
  }
  return context;
}
