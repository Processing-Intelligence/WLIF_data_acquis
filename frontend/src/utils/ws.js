/**
 * WebSocket 管理工具
 */
export class WsClient {
  constructor(url, onMessage, onOpen, onClose) {
    this.url = url
    this.onMessage = onMessage
    this.onOpen = onOpen
    this.onClose = onClose
    this.ws = null
    this.reconnectTimer = null
    this.heartbeatTimer = null
    this.manualClose = false
  }

  connect() {
    this.manualClose = false
    try {
      this.ws = new WebSocket(this.url)
      this.ws.onopen = () => {
        console.log('[WS] 连接成功')
        this.startHeartbeat()
        this.onOpen && this.onOpen()
      }
      this.ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data)
          this.onMessage && this.onMessage(data)
        } catch (e) {
          console.error('[WS] 消息解析失败', e)
        }
      }
      this.ws.onerror = (e) => {
        console.error('[WS] 连接错误', e)
      }
      this.ws.onclose = () => {
        console.log('[WS] 连接关闭')
        this.stopHeartbeat()
        this.onClose && this.onClose()
        if (!this.manualClose) {
          this.scheduleReconnect()
        }
      }
    } catch (e) {
      console.error('[WS] 创建连接失败', e)
      this.scheduleReconnect()
    }
  }

  startHeartbeat() {
    this.heartbeatTimer = setInterval(() => {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        this.ws.send('ping')
      }
    }, 30000)
  }

  stopHeartbeat() {
    if (this.heartbeatTimer) {
      clearInterval(this.heartbeatTimer)
      this.heartbeatTimer = null
    }
  }

  scheduleReconnect() {
    if (this.reconnectTimer) return
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null
      this.connect()
    }, 3000)
  }

  close() {
    this.manualClose = true
    this.stopHeartbeat()
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer)
      this.reconnectTimer = null
    }
    if (this.ws) {
      this.ws.close()
      this.ws = null
    }
  }
}
