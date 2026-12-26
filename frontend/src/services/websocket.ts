type MessageHandler = (data: unknown) => void

// Backend WS endpoint. Dev default: localhost:8000. Web deploy: VITE_API_BASE=""
// → derive from the page origin (same host that served the SPA).
function defaultWsUrl(): string {
  const base = (import.meta.env.VITE_API_BASE ?? 'http://localhost:8000').replace(/\/$/, '')
  if (base) return base.replace(/^http/, 'ws') + '/ws'  // http→ws, https→wss
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${window.location.host}/ws`
}

class WebSocketService {
  private ws: WebSocket | null = null
  private handlers = new Map<string, MessageHandler[]>()
  private url = ''
  private shouldReconnect = false
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null

  connect(url: string = defaultWsUrl()): void {
    if (this.ws?.readyState === WebSocket.OPEN) return
    this.url = url
    this.shouldReconnect = true
    this.ws = new WebSocket(url)

    this.ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data)
        const handlers = this.handlers.get(msg.type) || []
        handlers.forEach((h) => h(msg.payload))
      } catch {
        // ignore malformed messages
      }
    }

    this.ws.onclose = () => {
      this.ws = null
      if (this.shouldReconnect && !this.reconnectTimer) {
        this.reconnectTimer = setTimeout(() => {
          this.reconnectTimer = null
          this.connect(this.url)
        }, 2000)
      }
    }

    this.ws.onopen = () => {
      const handlers = this.handlers.get('__ws_open__') || []
      handlers.forEach((h) => h(null))
    }
  }

  disconnect(): void {
    this.shouldReconnect = false
    if (this.reconnectTimer) { clearTimeout(this.reconnectTimer); this.reconnectTimer = null }
    this.ws?.close()
    this.ws = null
  }

  on(type: string, handler: MessageHandler): void {
    const existing = this.handlers.get(type) || []
    existing.push(handler)
    this.handlers.set(type, existing)
  }

  off(type: string, handler: MessageHandler): void {
    const existing = this.handlers.get(type) || []
    this.handlers.set(
      type,
      existing.filter((h) => h !== handler),
    )
  }

  send(type: string, payload?: unknown): void {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type, payload }))
    }
  }
}

export const wsService = new WebSocketService()
