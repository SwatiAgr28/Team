// Phase 9: Real-time WebSocket hook with exponential backoff reconnection

import { useEffect, useState, useCallback } from 'react';
import type { WSEvent } from '../api/types';

export type ConnectionStatus = 'live' | 'reconnecting' | 'offline';

type EventHandler = (event: WSEvent) => void;

class WebSocketClient {
  private ws: WebSocket | null = null;
  private url: string;
  private reconnectAttempts = 0;
  private maxReconnectAttempts = 20;
  private baseDelay = 1000;
  private maxDelay = 10000;
  private reconnectTimer: any = null;
  private handlers = new Map<string, Set<EventHandler>>();
  private statusListeners = new Set<(status: ConnectionStatus) => void>();
  private status: ConnectionStatus = 'offline';
  private manualDisconnect = false;

  constructor(url: string) {
    this.url = url;
  }

  private setStatus(newStatus: ConnectionStatus) {
    if (this.status !== newStatus) {
      this.status = newStatus;
      this.statusListeners.forEach((listener) => listener(newStatus));
    }
  }

  public getStatus(): ConnectionStatus {
    return this.status;
  }

  public connect() {
    this.manualDisconnect = false;
    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }

    this.setStatus(this.reconnectAttempts === 0 ? 'offline' : 'reconnecting');

    try {
      this.ws = new WebSocket(this.url);

      this.ws.onopen = () => {
        this.reconnectAttempts = 0;
        this.setStatus('live');
      };

      this.ws.onmessage = (event) => {
        try {
          const parsed: WSEvent = JSON.parse(event.data);
          this.dispatchEvent(parsed);
        } catch {
          // ignore non-JSON frames
        }
      };

      this.ws.onclose = () => {
        this.ws = null;
        if (!this.manualDisconnect) {
          this.scheduleReconnect();
        } else {
          this.setStatus('offline');
        }
      };

      this.ws.onerror = () => {
        // will trigger onclose
      };
    } catch {
      this.scheduleReconnect();
    }
  }

  private scheduleReconnect() {
    this.setStatus('reconnecting');
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);

    if (this.reconnectAttempts >= this.maxReconnectAttempts) {
      this.setStatus('offline');
      return;
    }

    const delay = Math.min(
      this.baseDelay * Math.pow(1.5, this.reconnectAttempts) + Math.random() * 500,
      this.maxDelay
    );
    this.reconnectAttempts++;

    this.reconnectTimer = setTimeout(() => {
      this.connect();
    }, delay);
  }

  public disconnect() {
    this.manualDisconnect = true;
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this.setStatus('offline');
  }

  public send(msg: string) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(msg);
    }
  }

  public subscribe(eventType: string, handler: EventHandler) {
    if (!this.handlers.has(eventType)) {
      this.handlers.set(eventType, new Set());
    }
    this.handlers.get(eventType)!.add(handler);

    return () => {
      const set = this.handlers.get(eventType);
      if (set) {
        set.delete(handler);
        if (set.size === 0) this.handlers.delete(eventType);
      }
    };
  }

  public subscribeStatus(listener: (status: ConnectionStatus) => void) {
    this.statusListeners.add(listener);
    listener(this.status);
    return () => {
      this.statusListeners.delete(listener);
    };
  }

  private dispatchEvent(event: WSEvent) {
    // Specific handlers
    const handlers = this.handlers.get(event.type);
    if (handlers) {
      handlers.forEach((h) => h(event));
    }
    // Global wildcard handlers
    const allHandlers = this.handlers.get('*');
    if (allHandlers) {
      allHandlers.forEach((h) => h(event));
    }
  }
}

// Global singleton client so all components share the same connection
let clientInstance: WebSocketClient | null = null;

function getClientInstance(): WebSocketClient {
  if (!clientInstance) {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const host = window.location.host;
    const wsUrl = `${protocol}//${host}/ws`;
    clientInstance = new WebSocketClient(wsUrl);
    clientInstance.connect();
  }
  return clientInstance;
}

export function useWebSocket(eventType?: string, onEvent?: (event: WSEvent) => void) {
  const [status, setStatus] = useState<ConnectionStatus>('offline');
  const client = getClientInstance();

  useEffect(() => {
    const unsubStatus = client.subscribeStatus((newStatus) => {
      setStatus(newStatus);
    });
    return unsubStatus;
  }, [client]);

  useEffect(() => {
    if (!eventType || !onEvent) return;
    const unsub = client.subscribe(eventType, onEvent);
    return unsub;
  }, [client, eventType, onEvent]);

  const send = useCallback(
    (msg: string) => {
      client.send(msg);
    },
    [client]
  );

  return { status, send };
}
