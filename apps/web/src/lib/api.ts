import type {
  Cart,
  ChatMessage,
  ChatThreadSummary,
  DietType,
  Order,
  OrderPreview,
  OrderStatusEvent,
  UserPreferences,
  UserProfile,
} from '../types/twiggy'

const TOKEN_KEY = 'twiggy_genie_token'
const USER_KEY = 'twiggy_genie_user'
const THREAD_KEY_PREFIX = 'twiggy_genie_thread_'

export function getStoredThreadId(userId: string): string | null {
  return localStorage.getItem(`${THREAD_KEY_PREFIX}${userId}`)
}

export function saveStoredThreadId(userId: string, threadId: string): void {
  localStorage.setItem(`${THREAD_KEY_PREFIX}${userId}`, threadId)
}

export function clearStoredThreadId(userId: string): void {
  localStorage.removeItem(`${THREAD_KEY_PREFIX}${userId}`)
}

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function getStoredUser(): UserProfile | null {
  const raw = localStorage.getItem(USER_KEY)
  if (!raw) return null
  try {
    return JSON.parse(raw) as UserProfile
  } catch {
    return null
  }
}

export function saveAuthSession(token: string, user: UserProfile): void {
  localStorage.setItem(TOKEN_KEY, token)
  localStorage.setItem(USER_KEY, JSON.stringify(user))
}

export function clearAuthSession(): void {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
}

export class ApiError extends Error {
  code: string
  status: number
  details: Record<string, unknown>

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message)
    this.status = status
    this.code = code
    this.details = details
  }
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken()
  const headers = new Headers(init.headers)
  if (!headers.has('Content-Type') && init.body) {
    headers.set('Content-Type', 'application/json')
  }
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  const res = await fetch(path, { ...init, headers })
  if (!res.ok) {
    let code = 'HTTP_ERROR'
    let message = `Request failed with status ${res.status}`
    let details: Record<string, unknown> = {}
    try {
      const body = await res.json()
      const err = body.detail ?? body
      if (typeof err === 'object' && err !== null) {
        code = err.code ?? code
        message = err.message ?? message
        details = err.details ?? {}
      } else if (typeof err === 'string') {
        message = err
      }
    } catch {
      // keep fallback message
    }
    throw new ApiError(res.status, code, message, details)
  }

  return (await res.json()) as T
}

export async function createEvalToken(params: {
  diet: DietType
  allergens: string[]
  city: string
  budget: number
}): Promise<{ token: string; user: UserProfile }> {
  const data = await apiFetch<{ token: string; user: UserProfile }>('/api/eval/token', {
    method: 'POST',
    body: JSON.stringify(params),
  })
  saveAuthSession(data.token, data.user)
  return data
}

export async function login(
  email: string,
  password: string,
): Promise<{ token: string; user: UserProfile }> {
  const data = await apiFetch<{ token: string; user: UserProfile }>('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  })
  saveAuthSession(data.token, data.user)
  return data
}

export async function register(params: {
  email: string
  password: string
  diet: DietType
  allergens: string[]
  city: string
  default_budget: number
}): Promise<{ token: string; user: UserProfile }> {
  const data = await apiFetch<{ token: string; user: UserProfile }>('/api/auth/register', {
    method: 'POST',
    body: JSON.stringify(params),
  })
  saveAuthSession(data.token, data.user)
  return data
}

export async function fetchPreferences(): Promise<UserPreferences> {
  return apiFetch<UserPreferences>('/api/orders/preferences')
}

export async function fetchChatHistory(
  threadId: string,
): Promise<{ thread_id: string; messages: ChatMessage[] }> {
  return apiFetch<{ thread_id: string; messages: ChatMessage[] }>(
    `/api/chat/history?thread_id=${encodeURIComponent(threadId)}`,
  )
}

export async function fetchChatThreads(): Promise<{ threads: ChatThreadSummary[] }> {
  return apiFetch<{ threads: ChatThreadSummary[] }>('/api/chat/threads')
}

export async function deleteChatThread(threadId: string): Promise<{ status: string }> {
  return apiFetch<{ status: string }>(`/api/chat/threads/${encodeURIComponent(threadId)}`, {
    method: 'DELETE',
  })
}

export async function fetchMe(): Promise<UserProfile> {
  return apiFetch<UserProfile>('/api/auth/me')
}

export async function updateProfile(params: {
  diet?: DietType
  allergens?: string[]
  city?: string
  default_budget?: number
  address?: { lat: number; lng: number; line1: string; name?: string }
}): Promise<UserProfile> {
  const user = await apiFetch<UserProfile>('/api/auth/me', {
    method: 'PATCH',
    body: JSON.stringify(params),
  })
  const token = getStoredToken()
  if (token) saveAuthSession(token, user)
  return user
}

export async function fetchCart(): Promise<Cart> {
  return apiFetch<Cart>('/api/cart')
}

export async function updateCartItemQty(dishId: string, quantity: number): Promise<Cart> {
  return apiFetch<Cart>(`/api/cart/items/${encodeURIComponent(dishId)}`, {
    method: 'PATCH',
    body: JSON.stringify({ quantity }),
  })
}

export async function clearCart(): Promise<Cart> {
  return apiFetch<Cart>('/api/cart', { method: 'DELETE' })
}

export async function previewOrder(): Promise<OrderPreview> {
  return apiFetch<OrderPreview>('/api/cart/preview', { method: 'POST' })
}

export async function placeOrder(
  confirmationId: string,
  confirmHighValue: boolean,
): Promise<{ status: string; order: Order; message: string }> {
  return apiFetch('/api/orders', {
    method: 'POST',
    body: JSON.stringify({
      confirmation_id: confirmationId,
      confirm_high_value: confirmHighValue,
    }),
  })
}

export async function fetchOrders(): Promise<Order[]> {
  return apiFetch<Order[]>('/api/orders')
}

export async function cancelOrder(
  orderId: string,
): Promise<{ status: string; order: Order; message: string }> {
  return apiFetch(`/api/orders/${encodeURIComponent(orderId)}/cancel`, {
    method: 'POST',
  })
}

export interface ChatStreamHandlers {
  onToken: (text: string) => void
  onToolStart: (data: { id: string; name: string; args: Record<string, unknown> }) => void
  onToolEnd: (data: {
    id: string
    name: string
    status: 'ok' | 'blocked' | 'error'
    error_code?: string | null
    result: Record<string, unknown>
  }) => void
  onCartUpdated: (cart: Cart) => void
  onOrderPlaced: (order: Order) => void
  onDone: (data: { thread_id: string; tool_calls: number }) => void
  onError: (message: string) => void
}

async function consumeSSE(
  res: Response,
  onEvent: (event: string, data: string) => void,
  signal?: AbortSignal,
): Promise<void> {
  if (!res.body) return
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    if (signal?.aborted) {
      await reader.cancel()
      return
    }
    const { value, done } = await reader.read()
    if (done) break
    // Normalize CRLF (sent by sse-starlette) to LF across chunk boundaries
    buffer = (buffer + decoder.decode(value, { stream: true })).replace(/\r\n/g, '\n')

    // Split on blank line separating SSE frames
    let sepIndex = buffer.indexOf('\n\n')
    while (sepIndex !== -1) {
      const frame = buffer.slice(0, sepIndex)
      buffer = buffer.slice(sepIndex + 2)

      let eventName = 'message'
      const dataLines: string[] = []
      for (const line of frame.split('\n')) {
        if (line.startsWith('event:')) {
          eventName = line.slice(6).trim()
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trim())
        }
      }
      if (dataLines.length > 0) {
        onEvent(eventName, dataLines.join('\n'))
      }
      sepIndex = buffer.indexOf('\n\n')
    }
  }
}

export async function streamChat(
  params: { message: string; thread_id?: string | null },
  handlers: ChatStreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const token = getStoredToken()
  const res = await fetch('/api/chat/stream', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(params),
    signal,
  })

  if (!res.ok) {
    handlers.onError(`Chat stream failed with HTTP ${res.status}`)
    return
  }

  await consumeSSE(
    res,
    (event, data) => {
      try {
        const payload = JSON.parse(data)
        if (event === 'token') handlers.onToken(payload.content ?? '')
        else if (event === 'tool_start') handlers.onToolStart(payload)
        else if (event === 'tool_end') handlers.onToolEnd(payload)
        else if (event === 'cart_updated' && payload.cart) handlers.onCartUpdated(payload.cart)
        else if (event === 'order_placed' && payload.order) handlers.onOrderPlaced(payload.order)
        else if (event === 'done') handlers.onDone(payload)
        else if (event === 'error') handlers.onError(payload.message ?? 'Unknown error')
      } catch {
        if (event === 'error') handlers.onError(data)
      }
    },
    signal,
  )
}

export function subscribeOrderStream(
  orderId: string,
  onStatus: (ev: OrderStatusEvent) => void,
): () => void {
  const controller = new AbortController()
  const token = getStoredToken()
  let lastSeenStatus: string | null = null

  const emitIfNew = (ev: OrderStatusEvent) => {
    if (ev.status !== lastSeenStatus) {
      lastSeenStatus = ev.status
      onStatus(ev)
    }
  }

  void (async () => {
    // Reconnect gently if a serverless SSE connection closes before terminal status
    while (!controller.signal.aborted) {
      let reachedTerminal = false
      try {
        const res = await fetch(`/api/orders/${encodeURIComponent(orderId)}/stream`, {
          headers: token ? { Authorization: `Bearer ${token}` } : {},
          signal: controller.signal,
        })
        if (res.ok) {
          await consumeSSE(
            res,
            (event, data) => {
              if (event === 'status') {
                try {
                  const parsed = JSON.parse(data) as OrderStatusEvent
                  emitIfNew(parsed)
                  if (parsed.status === 'DELIVERED' || parsed.status === 'CANCELLED') {
                    reachedTerminal = true
                  }
                } catch {
                  // ignore malformed frame
                }
              }
            },
            controller.signal,
          )
        }
      } catch {
        if (controller.signal.aborted) return
      }

      if (reachedTerminal || controller.signal.aborted) return
      // Brief pause before reconnecting to serverless SSE window
      await new Promise((r) => window.setTimeout(r, 3000))
    }
  })()

  return () => controller.abort()
}
