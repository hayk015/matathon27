export const API_BASE = (import.meta.env.VITE_API_BASE || '').trim().replace(/\/+$/, '');

export function resolveApiUrl(path) {
  if (!path) return '';
  if (path.startsWith('http://') || path.startsWith('https://')) {
    return path;
  }
  return `${API_BASE}${path.startsWith('/') ? '' : '/'}${path}`;
}

export function getShareTargetUrl(backendShareUrl) {
  if (typeof window !== 'undefined') {
    const host = window.location.hostname;
    const isLocalHost = host === 'localhost' || host === '127.0.0.1';
    if (API_BASE || !isLocalHost) {
      return window.location.origin;
    }
  }
  return backendShareUrl || (typeof window !== 'undefined' ? window.location.origin : '');
}

export async function fetchRoomInfo() {
  const res = await fetch(`${API_BASE}/api/room`);
  if (!res.ok) throw new Error('Failed to load room information');
  return res.json();
}

export async function joinChatRoom({ displayName, avatar, userId }) {
  const res = await fetch(`${API_BASE}/api/chat/join`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      display_name: displayName,
      avatar: avatar || '',
      user_id: userId || null,
    }),
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.detail || 'Unable to join chat room');
  }
  return data;
}

export async function fetchMessages(limit = 120) {
  const res = await fetch(`${API_BASE}/api/chat/messages?limit=${limit}`);
  if (!res.ok) throw new Error('Failed to load messages');
  return res.json();
}

export function uploadChatFile({ file, userId, caption = '', replyToId = '', onProgress }) {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    form.append('file', file);
    form.append('user_id', userId);
    form.append('caption', caption);
    form.append('reply_to_id', replyToId);

    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${API_BASE}/api/chat/upload`);

    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && typeof onProgress === 'function') {
        onProgress(Math.round((e.loaded / e.total) * 100));
      }
    };

    xhr.onload = () => {
      try {
        const data = JSON.parse(xhr.responseText || '{}');
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(data);
        } else {
          reject(new Error(data.detail || 'File upload failed'));
        }
      } catch {
        reject(new Error('File upload failed'));
      }
    };

    xhr.onerror = () => reject(new Error('Network error during file upload'));
    xhr.send(form);
  });
}

// ---- Admin API ----

function adminHeaders(token) {
  return {
    'Content-Type': 'application/json',
    Authorization: `Bearer ${token}`,
  };
}

export async function adminLogin(username, password) {
  const res = await fetch(`${API_BASE}/api/admin/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || 'Login failed');
  return data;
}

export async function fetchAdminDashboard(token) {
  const res = await fetch(`${API_BASE}/api/admin/dashboard`, {
    headers: adminHeaders(token),
  });
  const data = await res.json();
  if (!res.ok) {
    const err = new Error(data.detail || 'Unauthorized');
    err.status = res.status;
    throw err;
  }
  return data;
}

export async function adminAction(token, path, body = null) {
  const res = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers: adminHeaders(token),
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || 'Admin action failed');
  return data;
}

export async function fetchReconInsights() {
  const res = await fetch(`${API_BASE}/api/recon/insights`);
  if (!res.ok) throw new Error('Failed to load RECON AI insights');
  return res.json();
}

export async function startCrowdSimulator(token, payload) {
  return adminAction(token, '/api/admin/crowd/start', payload);
}

export async function stopCrowdSimulator(token) {
  return adminAction(token, '/api/admin/crowd/stop');
}
