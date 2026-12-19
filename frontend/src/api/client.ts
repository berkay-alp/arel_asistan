// Backend ile konuşan küçük istemci. Tüm istekler göreli "/api" yoluna gider
// (geliştirmede Vite proxy'si, Docker'da nginx yönlendirir).

import type {
  ChangeItem,
  ChatDone,
  ChatMeta,
  CrawlProgress,
  CrawlRun,
  DocumentItem,
  EvalResponse,
  FeedbackItem,
  HomeData,
  Insights,
  LanInfo,
  LibraryDocument,
  LibraryList,
  LibrarySearchResult,
  SharedChat,
  ShareResult,
  Program,
  Source,
  Stats,
  ToolRules,
  UnansweredData,
} from './types'

const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? ''

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init: RequestInit = {}, token?: string | null): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(`${BASE}${path}`, { ...init, headers })
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`
    try {
      const body = await response.json()
      if (body?.detail) detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch {
      /* gövde JSON değil */
    }
    throw new ApiError(response.status, detail)
  }
  return response.json() as Promise<T>
}

// ---------------------------------------------------------------- sohbet (SSE)
export interface ChatHandlers {
  onSession?: (sessionId: string) => void
  onMeta?: (meta: ChatMeta) => void
  onToken?: (text: string) => void
  /** Güvenlik: o ana kadar gelen cevap bu metinle değiştirilir (talimat sızıntısı yakalandığında). */
  onReplace?: (text: string) => void
  onSources?: (sources: Source[]) => void
  onSuggestions?: (suggestions: string[]) => void
  onDone?: (done: ChatDone) => void
  onError?: (message: string) => void
}

/** POST /api/chat yanıtındaki Server-Sent Events akışını okur. */
export async function streamChat(
  question: string,
  sessionId: string | null,
  program: Program | null,
  handlers: ChatHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(`${BASE}/api/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify({ soru: question, oturum_id: sessionId, stream: true, program }),
    signal,
  })
  if (!response.ok || !response.body) {
    let detail = `Sunucu hatası (${response.status})`
    try {
      const body = await response.json()
      if (body?.detail) detail = String(body.detail)
    } catch {
      /* yoksay */
    }
    handlers.onError?.(detail)
    return
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''

  const dispatch = (frame: string) => {
    let event = 'message'
    const dataLines: string[] = []
    for (const rawLine of frame.split('\n')) {
      const line = rawLine.replace(/\r$/, '')
      if (line.startsWith(':')) continue // ping/yorum
      if (line.startsWith('event:')) event = line.slice(6).trim()
      else if (line.startsWith('data:')) dataLines.push(line.slice(5).replace(/^ /, ''))
    }
    if (!dataLines.length) return
    let data: unknown
    try {
      data = JSON.parse(dataLines.join('\n'))
    } catch {
      return
    }
    switch (event) {
      case 'session':
        handlers.onSession?.((data as { oturum_id: string }).oturum_id)
        break
      case 'meta':
        handlers.onMeta?.(data as ChatMeta)
        break
      case 'token':
        handlers.onToken?.((data as { text: string }).text)
        break
      case 'replace':
        handlers.onReplace?.((data as { text: string }).text)
        break
      case 'sources':
        handlers.onSources?.(data as Source[])
        break
      case 'suggestions':
        handlers.onSuggestions?.(data as string[])
        break
      case 'done':
        handlers.onDone?.(data as ChatDone)
        break
      case 'error':
        handlers.onError?.((data as { detail: string }).detail)
        break
    }
  }

  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')
    let separator = buffer.indexOf('\n\n')
    while (separator !== -1) {
      dispatch(buffer.slice(0, separator))
      buffer = buffer.slice(separator + 2)
      separator = buffer.indexOf('\n\n')
    }
  }
  if (buffer.trim()) dispatch(buffer)
}

// ---------------------------------------------------------------- diğer uç noktalar
export const api = {
  feedback: (messageId: number | undefined, sessionId: string | null, rating: 1 | -1, comment?: string) =>
    request<{ ok: boolean }>('/api/feedback', {
      method: 'POST',
      body: JSON.stringify({ message_id: messageId ?? null, oturum_id: sessionId, rating, yorum: comment ?? null }),
    }),
  stats: () => request<Stats>('/api/stats'),
  home: (program: Program | null) => request<HomeData>(`/api/home${program ? `?program=${program}` : ''}`),
  toolRules: (program: Program | null) =>
    request<ToolRules>(`/api/tools/rules${program ? `?program=${program}` : ''}`),
  library: () => request<LibraryList>('/api/library'),
  librarySearch: (query: string, signal?: AbortSignal) =>
    request<{ query: string; results: LibrarySearchResult[] }>(
      `/api/library/search?q=${encodeURIComponent(query)}`,
      { signal },
    ),
  libraryDocument: (id: number) => request<LibraryDocument>(`/api/library/${id}`),
  share: (sessionId: string) =>
    request<ShareResult>('/api/share', { method: 'POST', body: JSON.stringify({ oturum_id: sessionId }) }),
  sharedChat: (id: string) => request<SharedChat>(`/api/share/${encodeURIComponent(id)}`),
  sources: (params: Record<string, string | number | undefined> = {}) => {
    const query = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => v !== undefined && v !== '' && query.set(k, String(v)))
    return request<{ total: number; items: DocumentItem[] }>(`/api/sources?${query}`)
  },
  changes: (limit = 100) => request<{ items: ChangeItem[] }>(`/api/changes?limit=${limit}`),
  evalResults: () => request<EvalResponse>('/api/eval'),
  evalFileUrl: (name: string) => `${BASE}/api/eval/files/${encodeURIComponent(name)}`,

  // yönetim (token gerekir)
  login: (username: string, password: string) =>
    request<{ token: string; expires_at: number; kullanici_adi: string }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ kullanici_adi: username, sifre: password }),
    }),
  verify: (token: string) => request<{ ok: boolean }>('/api/admin/verify', {}, token),
  crawl: (token: string, katman: string, force = false) =>
    request<{ started: boolean; groups: string[] }>(
      '/api/admin/crawl',
      { method: 'POST', body: JSON.stringify({ katman, force }) },
      token,
    ),
  crawlStatus: (token: string) =>
    request<{ progress: CrawlProgress; runs: CrawlRun[] }>('/api/admin/crawl/status', {}, token),
  insights: (token: string, days = 14) => request<Insights>(`/api/admin/insights?days=${days}`, {}, token),
  unanswered: (token: string, days = 30) => request<UnansweredData>(`/api/admin/unanswered?days=${days}`, {}, token),
  lan: (token: string) => request<LanInfo>('/api/admin/lan', {}, token),
  adminFeedback: (token: string) =>
    request<{ summary: { up: number; down: number }; items: FeedbackItem[] }>('/api/admin/feedback', {}, token),
  simulate: (token: string, documentId: number, action: 'apply' | 'revert', text?: string) =>
    request<{ started: boolean }>(
      '/api/admin/simulate-change',
      { method: 'POST', body: JSON.stringify({ document_id: documentId, action, metin: text ?? null }) },
      token,
    ),
}
