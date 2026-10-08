// Backend API'sinin döndürdüğü veri tipleri.

export type SourceType =
  | 'yonetmelik'
  | 'yonerge'
  | 'prosedur'
  | 'ilke'
  | 'el_kitabi'
  | 'sayfa'
  | 'duyuru'
  | 'akademik_takvim'

export interface Source {
  index: number
  chunk_id: string
  document_id: number | null
  title: string
  short_title: string
  source_type: SourceType
  source_type_label: string
  article_no: string | null
  article_title: string | null
  section: string | null
  page: number | null
  url: string | null
  date: string | null
  citation: string
  quote: string
  text: string
  score: number
}

export interface ChatMeta {
  standalone_query: string
  search_query: string
  rewrite_method: string
  date_question: boolean
  top_score: number | null
  answerable: boolean
  timings_ms: Record<string, number>
}

export interface ChatDone {
  message_id?: number
  oturum_id?: string
  provider?: string
  latency_ms?: number
  top_score?: number | null
  fallback_reason?: string | null
}

export interface DocumentItem {
  id: number
  title: string
  url: string
  display_url: string
  source_type: SourceType
  source_type_label: string
  tier: number
  group: string
  status: 'aktif' | 'kaldirildi' | 'hata'
  content_kind: string | null
  chunk_count: number
  page_count: number | null
  char_count: number
  extraction_method: string | null
  published_at: string | null
  wp_modified: string | null
  last_crawled_at: string | null
  last_changed_at: string | null
  parent_url: string | null
  error: string | null
}

export interface ChangeItem {
  id: number
  document_id: number | null
  url: string
  title: string
  source_type: string | null
  source_type_label: string | null
  change_type: 'eklendi' | 'guncellendi' | 'kaldirildi' | 'hata'
  detail: string | null
  chunks_before: number | null
  chunks_after: number | null
  crawl_run_id: number | null
  created_at: string
}

export interface CrawlProgress {
  run_id: number | null
  running: boolean
  groups: string[]
  trigger: string
  stage: string
  total: number
  processed: number
  percent: number
  current_url: string | null
  counts: Record<string, number>
  started_at: string | null
  finished_at: string | null
  message: string | null
}

export interface CrawlRun {
  id: number
  groups: string[]
  trigger: string
  status: string
  started_at: string | null
  finished_at: string | null
  stats: { counts?: Record<string, number>; duration_s?: number; discovered?: number; errors?: string[] } | null
  error: string | null
}

export interface SchedulerJob {
  id: string
  name: string
  trigger: string
  next_run: string | null
}

export interface ServicesStatus {
  ready: boolean
  embedding_model: string
  reranker_model: string | null
  llm_provider: string
  llm_model: string
  llm_available: boolean
  llm_status: string
  vector_count: number | null
  bm25_count: number | null
  chunking_strategy: string
}

export interface Stats {
  documents: number
  documents_by_type: Record<string, number>
  documents_by_type_labels: Record<string, number>
  documents_by_tier: Record<string, number>
  documents_by_status: Record<string, number>
  chunks: number
  last_crawl: CrawlRun | null
  last_successful_crawl_at: string | null
  changes_24h: Record<string, number>
  changed_documents_24h: number
  crawl: CrawlProgress
  scheduler: SchedulerJob[]
  services: ServicesStatus
}

export interface FeedbackItem {
  id: number
  message_id: number | null
  rating: 1 | -1
  comment: string | null
  question: string | null
  answer: string | null
  created_at: string
}

export interface EvalResponse {
  available: boolean
  message?: string
  summary?: Record<string, unknown>
  markdown?: string
  images?: string[]
}
