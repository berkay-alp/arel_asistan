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

export type Program = 'onlisans_lisans' | 'lisansustu' | 'hazirlik' | 'tip'

export interface ChatMeta {
  standalone_query: string
  search_query: string
  rewrite_method: string
  date_question: boolean
  top_score: number | null
  answerable: boolean
  timings_ms: Record<string, number>
  style?: 'kisa' | 'detayli' | 'madde' | null
  language?: 'tr' | 'en'
  program?: Program | null
  intent?: string
  reused_previous?: boolean
}

export interface ChatDone {
  message_id?: number
  oturum_id?: string
  provider?: string
  latency_ms?: number
  top_score?: number | null
  fallback_reason?: string | null
  cached?: boolean
}

export interface HomeAnnouncement {
  id: number
  title: string
  url: string
  date: string | null
}

export interface CalendarEvent {
  title: string
  semester: string | null
  start: string
  end: string
  label: string
  ongoing: boolean
  days_left: number
  days_to_end: number
}

/** Bir belgedeki değişikliğin sade dilli özeti (önce kural tabanlı, sonra yapay zekâ). */
export interface ChangeSummaryItem {
  id: number
  change_id: number
  document_id: number
  title: string
  short_title: string
  source_type: string | null
  summary: string
  status: 'bekliyor' | 'hazir' | 'otomatik'
  model: string | null
  simulated: boolean
  created_at: string | null
  sections: { key: string | null; label: string; title: string; kind: 'modified' | 'added' | 'removed' }[]
}

/** Kütüphanede son 30 günde değişen madde: önceki ve yeni cümleler. */
export interface SectionChange {
  kind: 'modified' | 'added'
  date: string | null
  simulated: boolean
  changes: { before: string | null; after: string | null }[]
  text: string | null
}

export interface HomeData {
  announcements: HomeAnnouncement[]
  upcoming: { calendar: string | null; url: string | null; events: CalendarEvent[] }
  changes?: ChangeSummaryItem[]
}

/** Hesaplayıcı kuralları: programın yönetmeliğinden okunan değerler ve okundukları madde. */
export interface GradeRule {
  letter: string
  coefficient: number
  min: number
  max: number
}

export interface ToolRules {
  program: Program
  regulation: { document_id: number; title: string; short_title: string; url: string } | null
  grades: { rows: GradeRule[]; na_as_ff: boolean; extracted: boolean; source: Source | null } | null
  attendance: { theory_min_pct: number; practice_min_pct: number; extracted: boolean; source: Source | null }
  semester_weeks: { weeks: number; extracted: boolean; source: Source | null }
  honors: { honor: [number, number] | null; high_honor: [number, number] | null; source: Source | null } | null
  graduation: { min_gpa: number | null; source: Source | null } | null
  average: { source: Source | null } | null
}

/** Yönetmelik kütüphanesi */
export interface LibraryItem {
  id: number
  title: string
  short_title: string
  url: string
  source_type: SourceType
  source_type_label: string
  program: string | null
  articles: number
  chunks: number
  last_changed_at: string | null
  last_crawled_at: string | null
}

export interface LibraryList {
  items: LibraryItem[]
  featured: number[]
  types: Record<string, string>
  recent_changes?: ChangeSummaryItem[]
}

export interface LibraryHit {
  key: string
  number: string | null
  title: string
  snippet: string
}

export interface LibrarySearchResult extends LibraryItem {
  matches: number
  best: number
  hits: LibraryHit[]
  title_match: boolean
}

export interface LibrarySection {
  key: string
  kind: 'madde' | 'giris' | 'ek' | 'metin'
  number: string | null
  title: string
  part: string | null
  text: string
  chunk_ids: string[]
}

export interface LibraryDocument extends LibraryItem {
  published_at: string | null
  sections: LibrarySection[]
  events: CalendarEvent[]
  changes: { change_type: string; detail: string | null; created_at: string | null }[]
  summaries?: ChangeSummaryItem[]
  changed_sections?: Record<string, SectionChange>
}

/** Paylaşılan sohbet (sunucudaki gerçek kayıtlardan salt okunur kopya). */
export interface SharedMessage {
  role: 'user' | 'assistant'
  content: string
  provider: string | null
  sources: Source[]
}

export interface SharedChat {
  id: string
  title: string
  messages: SharedMessage[]
  views: number
  created_at: string | null
  expires_at: string | null
}

export interface ShareResult {
  id: string
  path: string
  url: string
  qr_svg: string | null
  lan: boolean
  expires_at: string | null
}

export interface UsageDay {
  date: string
  questions: number
  answered: number
  not_answered: number
  smalltalk: number
}

export interface Insights {
  days: number
  totals: {
    questions: number
    university_questions: number
    sessions: number
    blocked?: number
    not_answered: number
    not_answered_rate: number | null
    feedback_up: number
    feedback_down: number
    satisfaction: number | null
    median_latency_ms: number | null
  }
  daily: UsageDay[]
  topics: { topic: string; count: number }[]
  providers: Record<string, number>
}

export interface UnansweredData {
  days: number
  not_found: { question: string; count: number; last_asked: string; topic: string; top_score: number | null }[]
  negative_feedback: { id: number; question: string | null; answer: string; comment: string | null; created_at: string }[]
  not_found_by_topic: Record<string, number>
  /** Güvenlik filtresinin engellediği istem enjeksiyonu denemeleri */
  blocked?: { question: string; created_at: string; category: string; category_label: string }[]
}

export interface LanInfo {
  enabled: boolean
  port: number
  urls: string[]
  qr_svg: string | null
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
  summary?: string | null
  summary_status?: 'bekliyor' | 'hazir' | 'otomatik' | null
  simulated?: boolean | null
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
