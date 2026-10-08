import { useState } from 'react'
import { Loader2, Play, RefreshCw } from 'lucide-react'
import clsx from 'clsx'
import { api } from '../../api/client'
import type { CrawlProgress } from '../../api/types'
import { relativeTime } from '../../lib/format'
import { Card } from './Card'

const TIERS = [
  { value: 'all', label: 'Tüm katmanlar' },
  { value: '1', label: 'Katman 1 — Yönetmelik ve yönergeler' },
  { value: '2', label: 'Katman 2 — Öğrenci rehberi + akademik takvim' },
  { value: '3', label: 'Katman 3 — Duyurular (son 6 ay)' },
  { value: '4', label: 'Katman 4 — Akademik birimler' },
]

const COUNT_LABELS: Record<string, { label: string; className: string }> = {
  eklendi: { label: 'Eklendi', className: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-200' },
  guncellendi: { label: 'Güncellendi', className: 'bg-sky-100 text-sky-700 dark:bg-sky-900/40 dark:text-sky-200' },
  degismedi: { label: 'Değişmedi', className: 'bg-slate-100 text-slate-600 dark:bg-arel-800 dark:text-slate-300' },
  kaldirildi: { label: 'Kaldırıldı', className: 'bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-200' },
  hata: { label: 'Hata', className: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200' },
  atlandi: { label: 'Atlandı', className: 'bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300' },
  kisisel_veri_eki_atlandi: { label: 'Kişisel veri eki atlandı', className: 'bg-fuchsia-100 text-fuchsia-700 dark:bg-fuchsia-900/40 dark:text-fuchsia-200' },
}

interface Props {
  token: string
  progress: CrawlProgress | null
  onStarted: () => void
}

/** "Şimdi tara" butonu ve canlı ilerleme çubuğu. */
export function CrawlControl({ token, progress, onStarted }: Props) {
  const [tier, setTier] = useState('all')
  const [force, setForce] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const running = progress?.running ?? false

  const start = async () => {
    setMessage(null)
    try {
      await api.crawl(token, tier, force)
      onStarted()
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Tarama başlatılamadı')
    }
  }

  const percent = progress ? Math.min(100, progress.percent) : 0
  return (
    <Card title="Tarama" icon={<RefreshCw size={16} />}>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <select
          value={tier}
          onChange={(e) => setTier(e.target.value)}
          disabled={running}
          className="flex-1 rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm dark:border-arel-700 dark:bg-arel-900"
        >
          {TIERS.map((t) => (
            <option key={t.value} value={t.value}>
              {t.label}
            </option>
          ))}
        </select>
        <label className="flex items-center gap-1.5 text-xs text-slate-600 dark:text-slate-300" title="lastmod ve 304 kısayollarını atlar; içerik hash'i yine karşılaştırılır">
          <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} disabled={running} />
          Zorla
        </label>
        <button
          type="button"
          onClick={() => void start()}
          disabled={running}
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-arel-700 px-4 py-2 text-sm font-semibold text-white shadow transition hover:bg-arel-600 disabled:cursor-not-allowed disabled:opacity-60 dark:bg-gold-500 dark:text-arel-950 dark:hover:bg-gold-400"
        >
          {running ? <Loader2 size={16} className="animate-spin" /> : <Play size={16} />}
          {running ? 'Taranıyor…' : 'Şimdi tara'}
        </button>
      </div>
      {message && <p className="mt-2 text-xs text-rose-600">{message}</p>}

      {progress && (progress.running || progress.finished_at) && (
        <div className="mt-4">
          <div className="mb-1.5 flex items-center justify-between text-xs text-slate-600 dark:text-slate-300">
            <span className="font-semibold">
              {progress.running ? `Aşama: ${progress.stage}` : `Son tarama ${progress.stage}`}
              {progress.groups.length > 0 && <span className="font-normal text-slate-400"> · {progress.groups.join(', ')}</span>}
            </span>
            <span>
              {progress.processed}/{progress.total} · %{Math.round(percent)}
            </span>
          </div>
          <div className="h-3 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-arel-800">
            <div
              className={clsx(
                'h-full rounded-full bg-gradient-to-r from-arel-600 via-arel-500 to-gold-500 transition-all duration-500',
                progress.running && 'animate-pulse',
              )}
              style={{ width: `${percent}%` }}
            />
          </div>
          {progress.running && progress.current_url && (
            <p className="mt-1.5 truncate text-[11px] text-slate-400" title={progress.current_url}>
              {decodeURIComponent(progress.current_url)}
            </p>
          )}
          {!progress.running && progress.finished_at && (
            <p className="mt-1.5 text-[11px] text-slate-400">Bitti: {relativeTime(progress.finished_at)}</p>
          )}
          <div className="mt-2 flex flex-wrap gap-1.5">
            {Object.entries(progress.counts)
              .filter(([, v]) => v > 0)
              .map(([key, value]) => (
                <span key={key} className={clsx('rounded-md px-2 py-0.5 text-xs font-medium', COUNT_LABELS[key]?.className ?? COUNT_LABELS.atlandi.className)}>
                  {COUNT_LABELS[key]?.label ?? key}: {value}
                </span>
              ))}
          </div>
          {progress.message && <p className="mt-2 text-xs text-rose-600">{progress.message}</p>}
        </div>
      )}
    </Card>
  )
}
