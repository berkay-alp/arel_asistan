import { useCallback, useState } from 'react'
import {
  Activity,
  BarChart3,
  Clock3,
  FileStack,
  History,
  Layers,
  LineChart,
  LogOut,
  MessageSquareWarning,
  ScrollText,
  SearchX,
  Table2,
} from 'lucide-react'
import clsx from 'clsx'
import { api, ApiError } from '../api/client'
import type { DocumentItem } from '../api/types'
import { usePolling } from '../hooks/usePolling'
import { formatDateTime, formatNumber, relativeTime } from '../lib/format'
import { Card, StatCard } from '../components/admin/Card'
import { ChangeTimeline } from '../components/admin/ChangeTimeline'
import { CrawlControl } from '../components/admin/CrawlControl'
import { DocumentsTable } from '../components/admin/DocumentsTable'
import { EvalResults } from '../components/admin/EvalResults'
import { FeedbackList } from '../components/admin/FeedbackList'
import { LanCard } from '../components/admin/LanCard'
import { LoginForm } from '../components/admin/LoginForm'
import { RunsTable } from '../components/admin/RunsTable'
import { SchedulerCard, ServicesCard } from '../components/admin/SystemCard'
import { UnansweredList } from '../components/admin/UnansweredList'
import { UsageInsights } from '../components/admin/UsageInsights'
import { StatusBadge } from '../components/TypeBadge'
import { typeLabel } from '../lib/docTypes'

// Kullanıcı adı + şifre ile alınan süreli oturum anahtarı (eski ADMIN_TOKEN kaydı kullanılmaz)
const TOKEN_KEY = 'arel-asistan-admin-session'
type Tab = 'usage' | 'unanswered' | 'changes' | 'documents' | 'feedback' | 'eval' | 'runs'

function readToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export function AdminPage() {
  const [token, setToken] = useState<string | null>(readToken)

  const login = (value: string) => {
    try {
      localStorage.setItem(TOKEN_KEY, value)
    } catch {
      /* yoksay */
    }
    setToken(value)
  }
  const logout = useCallback(() => {
    try {
      localStorage.removeItem(TOKEN_KEY)
    } catch {
      /* yoksay */
    }
    setToken(null)
  }, [])

  if (!token) return <LoginForm onLogin={login} />
  return <Dashboard token={token} onLogout={logout} />
}

function Dashboard({ token, onLogout }: { token: string; onLogout: () => void }) {
  const [tab, setTab] = useState<Tab>('usage')
  const [usageDays, setUsageDays] = useState(14)
  const [notice, setNotice] = useState<string | null>(null)

  const status = usePolling(async () => {
    try {
      return await api.crawlStatus(token)
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) onLogout()
      throw err
    }
  }, 2000)
  const running = status.data?.progress.running ?? false
  const stats = usePolling(() => api.stats(), running ? 3000 : 15000, [running])
  const changes = usePolling(() => api.changes(80), running ? 3000 : 20000, [running])
  const docs = usePolling(() => api.sources({ limit: 2000 }), tab === 'documents' ? (running ? 5000 : 30000) : null, [tab, running])
  const feedback = usePolling(() => api.adminFeedback(token), tab === 'feedback' ? 20000 : null, [tab])
  const evalData = usePolling(() => api.evalResults(), tab === 'eval' ? 60000 : null, [tab])
  const insights = usePolling(() => api.insights(token, usageDays), tab === 'usage' ? 30000 : null, [tab, usageDays])
  const unanswered = usePolling(() => api.unanswered(token, 30), tab === 'unanswered' ? 30000 : null, [tab])
  const lan = usePolling(() => api.lan(token), 60000)

  const refreshAll = () => {
    void status.refresh()
    void stats.refresh()
    void changes.refresh()
  }

  const simulate = async (doc: DocumentItem, action: 'apply' | 'revert') => {
    let text: string | undefined
    if (action === 'apply') {
      const answer = window.prompt(
        `“${doc.title}” belgesinde ne değişsin? (yalnızca bu sistemde, test amaçlı)\n\n` +
          '• Boş bırakın: belgeye bir test paragrafı eklenir.\n' +
          '• "eski => yeni" yazın: metinde ilk geçen yer değişir (ör. en az %70 => en az %60).\n' +
          '• Başka bir metin yazın: belgeye eklenir (yeni madde için son madde numarasının bir fazlası, ' +
          'ör. "MADDE 54 – (1) ...").\n\n' +
          'Değişiklik özeti açılış ekranında ve kütüphanede görünür. Gösterimden sonra "Geri al" ile eski hâline döndürün.',
        '',
      )
      if (answer === null) return
      text = answer.trim() || undefined
    }
    try {
      await api.simulate(token, doc.id, action, text)
      setNotice(
        action === 'apply'
          ? `“${doc.title}” belgesine test değişikliği uygulandı; yalnızca bu belge yeniden taranıyor, ardından değişiklik özetlenecek.`
          : `“${doc.title}” belgesindeki test değişikliği geri alınıyor.`,
      )
      setTab('changes')
      refreshAll()
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Simülasyon başlatılamadı')
    }
  }

  const s = stats.data
  const lastCrawl = s?.last_crawl
  const tabs: { key: Tab; label: string; icon: typeof History }[] = [
    { key: 'usage', label: 'Kullanım', icon: LineChart },
    { key: 'unanswered', label: 'Cevaplanamayanlar', icon: SearchX },
    { key: 'changes', label: 'Değişiklik geçmişi', icon: History },
    { key: 'documents', label: 'Belgeler', icon: Table2 },
    { key: 'feedback', label: 'Geri bildirimler', icon: MessageSquareWarning },
    { key: 'eval', label: 'Değerlendirme', icon: BarChart3 },
    { key: 'runs', label: 'Tarama geçmişi', icon: ScrollText },
  ]

  return (
    <div className="mx-auto w-full max-w-6xl px-3 py-5 sm:px-6">
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900 dark:text-white">Yönetim Paneli</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">İndeks durumu, otomatik güncellemeler ve değerlendirme sonuçları</p>
        </div>
        <button
          type="button"
          onClick={onLogout}
          className="ml-auto inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-600 hover:border-rose-300 hover:text-rose-600 dark:border-arel-700 dark:text-slate-300"
        >
          <LogOut size={15} /> Çıkış
        </button>
      </div>

      {notice && (
        <div className="fade-in mb-4 flex items-start justify-between gap-3 rounded-xl border border-violet-200 bg-violet-50 px-4 py-2.5 text-sm text-violet-800 dark:border-violet-800 dark:bg-violet-900/30 dark:text-violet-100">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice(null)} className="text-violet-500">✕</button>
        </div>
      )}

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label="Belge sayısı"
          value={formatNumber(s?.documents)}
          icon={<FileStack size={20} />}
          hint={
            s && (
              <div className="flex flex-wrap gap-x-2 gap-y-0.5">
                {Object.entries(s.documents_by_type).map(([k, v]) => (
                  <span key={k}>
                    {typeLabel(k)}: <b className="text-slate-700 dark:text-slate-200">{v}</b>
                  </span>
                ))}
              </div>
            )
          }
        />
        <StatCard label="Chunk sayısı" value={formatNumber(s?.chunks)} icon={<Layers size={20} />} accent="gold"
          hint={s ? `Vektör: ${formatNumber(s.services.vector_count)} · BM25: ${formatNumber(s.services.bm25_count)}` : undefined} />
        <StatCard
          label="Son tarama"
          value={<span className="text-2xl">{lastCrawl ? relativeTime(lastCrawl.finished_at ?? lastCrawl.started_at) : '—'}</span>}
          icon={<Clock3 size={20} />}
          accent="emerald"
          hint={lastCrawl && (
            <span className="flex flex-wrap items-center gap-1.5">
              <StatusBadge status={lastCrawl.status} />
              {formatDateTime(lastCrawl.finished_at ?? lastCrawl.started_at)}
            </span>
          )}
        />
        <StatCard
          label="Son 24 saatte değişen"
          value={formatNumber(s?.changed_documents_24h)}
          icon={<Activity size={20} />}
          accent="violet"
          hint={s && Object.entries(s.changes_24h).map(([k, v]) => `${k}: ${v}`).join(' · ')}
        />
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <CrawlControl token={token} progress={status.data?.progress ?? null} onStarted={refreshAll} />
        </div>
        <ServicesCard services={s?.services} />
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <SchedulerCard jobs={s?.scheduler} />
        </div>
        <LanCard info={lan.data} />
      </div>

      <div className="mt-6">
        <div className="thin-scroll mb-3 flex gap-1 overflow-x-auto border-b border-slate-200 dark:border-arel-800">
          {tabs.map(({ key, label, icon: Icon }) => (
            <button
              key={key}
              type="button"
              onClick={() => setTab(key)}
              className={clsx(
                '-mb-px inline-flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-sm font-medium transition',
                tab === key
                  ? 'border-gold-500 text-arel-700 dark:text-gold-300'
                  : 'border-transparent text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200',
              )}
            >
              <Icon size={15} /> {label}
            </button>
          ))}
        </div>
        <Card>
          {tab === 'usage' && <UsageInsights data={insights.data} days={usageDays} onDaysChange={setUsageDays} />}
          {tab === 'unanswered' && <UnansweredList data={unanswered.data} />}
          {tab === 'changes' && <ChangeTimeline items={changes.data?.items ?? []} />}
          {tab === 'documents' && (
            <DocumentsTable items={docs.data?.items ?? []} onSimulate={(d, a) => void simulate(d, a)} simulateDisabled={running} />
          )}
          {tab === 'feedback' && <FeedbackList items={feedback.data?.items ?? []} summary={feedback.data?.summary ?? { up: 0, down: 0 }} />}
          {tab === 'eval' && <EvalResults data={evalData.data} />}
          {tab === 'runs' && <RunsTable runs={status.data?.runs ?? []} />}
        </Card>
      </div>
    </div>
  )
}
