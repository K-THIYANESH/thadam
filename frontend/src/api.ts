export const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000/api';
export const API_ROOT = API_BASE.replace(/\/api(\/v1)?\/?$/, '');

const ACCESS_KEY = 'thadam_access_token';
const REFRESH_KEY = 'thadam_refresh_token';

export function getStoredTokens() {
  return {
    access: localStorage.getItem(ACCESS_KEY),
    refresh: localStorage.getItem(REFRESH_KEY),
  };
}

export function setStoredTokens(access: string | null, refresh: string | null) {
  if (access) localStorage.setItem(ACCESS_KEY, access);
  else localStorage.removeItem(ACCESS_KEY);
  if (refresh) localStorage.setItem(REFRESH_KEY, refresh);
  else localStorage.removeItem(REFRESH_KEY);
}

function resolvePath(path: string): string {
  if (path.startsWith('http://') || path.startsWith('https://')) return path;
  if (path.startsWith('/api/')) return API_ROOT + path;
  if (path.startsWith('/v1/')) return API_ROOT + '/api' + path;
  return API_ROOT + '/api/v1' + (path.startsWith('/') ? path : '/' + path);
}

let refreshPromise: Promise<string | null> | null = null;

async function tryRefreshToken(): Promise<string | null> {
  if (refreshPromise) return refreshPromise;
  const { refresh } = getStoredTokens();
  if (!refresh) return null;
  refreshPromise = (async () => {
    try {
      const resp = await fetch(resolvePath('/auth/refresh'), {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: refresh }),
      });
      if (!resp.ok) {
        setStoredTokens(null, null);
        return null;
      }
      const data = await resp.json();
      setStoredTokens(data.access_token, data.refresh_token);
      return data.access_token as string;
    } catch {
      return null;
    } finally {
      refreshPromise = null;
    }
  })();
  return refreshPromise;
}

export async function apiRequest<T = any>(path: string, init: RequestInit = {}, retryAuth = true): Promise<T> {
  const { access } = getStoredTokens();
  const headers = new Headers(init.headers || {});
  if (!(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (access && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${access}`);
  }

  const resp = await fetch(resolvePath(path), {
    ...init,
    credentials: 'include',
    headers,
  });

  if (resp.status === 401 && retryAuth && !path.includes('/auth/login') && !path.includes('/auth/refresh')) {
    const nextTok = await tryRefreshToken();
    if (nextTok) {
      return apiRequest<T>(path, init, false);
    }
  }

  if (!resp.ok) {
    let msg = `Request failed (${resp.status})`;
    try {
      const err = await resp.json();
      if (typeof err.detail === 'string') msg = err.detail;
      else if (Array.isArray(err.detail)) msg = err.detail.map((d: any) => d.msg || JSON.stringify(d)).join('; ');
    } catch {
      // keep status text
    }
    throw new Error(msg);
  }

  const ct = resp.headers.get('content-type') || '';
  if (ct.includes('application/json')) return resp.json();
  return (await resp.text()) as unknown as T;
}

export async function apiDownload(path: string, filename: string): Promise<void> {
  const { access } = getStoredTokens();
  const headers: Record<string, string> = {};
  if (access) headers['Authorization'] = `Bearer ${access}`;
  const resp = await fetch(resolvePath(path), { credentials: 'include', headers });
  if (!resp.ok) {
    let msg = `Download failed (${resp.status})`;
    try {
      const err = await resp.json();
      msg = err.detail || msg;
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  const blob = await resp.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export function authenticatedMediaUrl(pathOrUrl: string | null | undefined): string {
  if (!pathOrUrl) return '';
  const full = pathOrUrl.startsWith('http') ? pathOrUrl : API_ROOT + pathOrUrl;
  const { access } = getStoredTokens();
  if (!access) return full;
  const sep = full.includes('?') ? '&' : '?';
  return `${full}${sep}access_token=${encodeURIComponent(access)}`;
}

export function fmtDate(iso?: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}
