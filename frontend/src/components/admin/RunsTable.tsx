import type { CrawlRun } from '../../api/types'
import { formatDateTime } from '../../lib/format'
import { StatusBadge } from '../TypeBadge'

const TRIGGER_LABELS: Record<string, string> = {
  manuel: 'Elle (panel)',
  cli: 'Komut satırı',
  'cli:simulasyon': 'Komut satırı · simülasyon',
  'cli:yeniden-isleme': 'Komut satırı · yeniden işleme',
  baslangic: 'İlk açılış',
  'simulasyon:apply': 'Panel · değişiklik simülasyonu',
  'simulasyon:revert': 'Panel · simülasyonu geri alma',
  'zamanlayici:duyurular': 'Zamanlayıcı · duyurular',
  'zamanlayici:mevzuat': 'Zamanlayıcı · mevzuat',
  'zamanlayici:haftalik': 'Zamanlayıcı · haftalık',
  'zamanlayici:telafi': 'Zamanlayıcı · kaçırılanların telafisi',
}

export function RunsTable({ runs }: { runs: CrawlRun[] }) {
  if (!runs.length) return <p className="text-sm text-slate-500">Henüz tarama yapılmadı.</p>
  return (
    <div className="thin-scroll overflow-x-auto rounded-xl border border-slate-200 dark:border-arel-800">
      <table className="w-full min-w-[640px] text-left text-sm">
        <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500 dark:bg-arel-900 dark:text-slate-400">
          <tr>
            <th className="px-3 py-2">#</th>
            <th className="px-3 py-2">Tetikleyen</th>
            <th className="px-3 py-2">Gruplar</th>
            <th className="px-3 py-2">Durum</th>
            <th className="px-3 py-2">Başlangıç</th>
            <th className="px-3 py-2">Süre</th>
            <th className="px-3 py-2">Sonuç</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100 dark:divide-arel-800">
          {runs.map((run) => (
            <tr key={run.id}>
              <td className="px-3 py-2 tabular-nums text-slate-500">{run.id}</td>
              <td className="px-3 py-2">{TRIGGER_LABELS[run.trigger] ?? run.trigger}</td>
              <td className="px-3 py-2 text-xs text-slate-500">{run.groups.join(', ') || 'tek belge'}</td>
              <td className="px-3 py-2"><StatusBadge status={run.status} /></td>
              <td className="whitespace-nowrap px-3 py-2 text-xs">{formatDateTime(run.started_at)}</td>
              <td className="px-3 py-2 text-xs tabular-nums">{run.stats?.duration_s ? `${Math.round(run.stats.duration_s)} sn` : '—'}</td>
              <td className="px-3 py-2 text-xs text-slate-600 dark:text-slate-300">
                {run.stats?.counts
                  ? Object.entries(run.stats.counts)
                      .filter(([, v]) => v)
                      .map(([k, v]) => `${k}: ${v}`)
                      .join(' · ')
                  : run.error ?? '—'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
