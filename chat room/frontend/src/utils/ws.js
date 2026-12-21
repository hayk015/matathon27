export class ChatWebSocketClient {
  constructor({ roomId, userId, onEvent, onStatusChange }) {
    this.roomId = roomId;
    this.userId = userId;
    this.onEvent = onEvent;
    this.onStatusChange = onStatusChange;

    this.ws = null;
    this.closedIntentionally = false;
    this.reconnectAttempts = 0;
    this.reconnectTimer = null;
    this.heartbeatTimer = null;
    this.pendingQueue = [];
  }

  _buildUrl() {
    const envWs = (import.meta.env.VITE_WS_URL || '').trim().replace(/\/+$/, '');
    const envApi = (import.meta.env.VITE_API_BASE || '').trim().replace(/\/+$/, '');
    let base = envWs;
    if (!base && envApi) {
      base = envApi.replace(/^https:/i, 'wss:').replace(/^http:/i, 'ws:');
    }
    if (!base) {
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      base = `${proto}//${window.location.host}`;
    }
    return `${base}/ws/${encodeURIComponent(this.roomId)}?user_id=${encodeURIComponent(this.userId)}`;
  }

  connect() {
    this.closedIntentionally = false;
    this._clearTimers();
    this.onStatusChange('connecting');

    try {
      this.ws = new WebSocket(this._buildUrl());
    } catch {
      this._scheduleReconnect();
      return;
    }

    this.ws.onopen = () => {
      this.reconnectAttempts = 0;
      this.onStatusChange('connected');
      this._startHeartbeat();
      // Flush queued messages sent during brief disconnect
      while (this.pendingQueue.length > 0 && this.ws?.readyState === WebSocket.OPEN) {
        const item = this.pendingQueue.shift();
        this.ws.send(JSON.stringify(item));
      }
    };

    this.ws.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data);
        this.onEvent(payload);
      } catch {
        // Ignore malformed frames
      }
    };

    this.ws.onclose = (event) => {
      this._clearTimers();
      if (event.code === 4003) {
        this.closedIntentionally = true;
        this.onStatusChange('kicked');
        return;
      }
      if (!this.closedIntentionally) {
        this.onStatusChange('reconnecting');
        this._scheduleReconnect();
      } else {
        this.onStatusChange('disconnected');
      }
    };

    this.ws.onerror = () => {
      // onclose handles reconnection
    };
  }

  _startHeartbeat() {
    this.heartbeatTimer = setInterval(() => {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        this.ws.send(JSON.stringify({ type: 'ping' }));
      }
    }, 20000);
  }

  _scheduleReconnect() {
    if (this.closedIntentionally) return;
    const delay = Math.min(1000 * Math.pow(1.5, this.reconnectAttempts), 10000);
    this.reconnectAttempts += 1;
    this.reconnectTimer = setTimeout(() => {
      this.connect();
    }, delay);
  }

  _clearTimers() {
    if (this.heartbeatTimer) {
      clearInterval(this.heartbeatTimer);
      this.heartbeatTimer = null;
    }
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  send(payload) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(payload));
      return true;
    }
    // Queue chat messages briefly if reconnecting
    if (payload.type === 'message') {
      this.pendingQueue.push(payload);
    }
    return false;
  }

  disconnect() {
    this.closedIntentionally = true;
    this._clearTimers();
    if (this.ws) {
      this.ws.close(1000, 'User left');
      this.ws = null;
    }
    this.onStatusChange('disconnected');
  }
}
