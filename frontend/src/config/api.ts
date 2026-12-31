const envUrl = (import.meta as any).env?.VITE_API_BASE_URL?.trim();
const isDev = Boolean((import.meta as any).env?.DEV);

// In production single-server deployment (FastAPI serving frontend/dist), default to same-origin ('').
// For split deployment (e.g. Vercel frontend + Cloud backend), set VITE_API_BASE_URL.
export const API_BASE: string = envUrl
  ? envUrl.replace(/\/$/, '')
  : isDev
    ? 'http://localhost:8000'
    : '';

export function getWsUrl(path: string): string {
  const cleanPath = path.startsWith('/') ? path : `/${path}`;
  if (API_BASE) {
    return `${API_BASE.replace(/^http/, 'ws')}${cleanPath}`;
  }
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}${cleanPath}`;
}
