import { CalendarClock, Cpu } from 'lucide-react'
import clsx from 'clsx'
import type { SchedulerJob, ServicesStatus } from '../../api/types'
import { formatDateTime, relativeTime } from '../../lib/format'
import { Card } from './Card'

export function ServicesCard({ services }: { services: ServicesStatus | undefined }) {
  if (!services) return null
  const row = (label: string, value: string, ok?: boolean) => (
    <div className="flex items-center justify-between gap-2 py-1.5 text-sm">
      <span className="text-slate-500 dark:text-slate-400">{label}</span>
      <span className="flex items-center gap-1.5 truncate font-medium text-slate-800 dark:text-slate-100" title={value}>
        {ok !== undefined && <span className={clsx('h-2 w-2 shrink-0 rounded-full', ok ? 'bg-emerald-500' : 'bg-amber-500')} />}
        <span className="truncate">{value}</span>
      </span>
    </div>
  )
  return (
    <Card title="Sistem" icon={<Cpu size={16} />}>
      <div className="divide-y divide-slate-100 dark:divide-arel-800">
        {row('Durum', services.ready ? 'Hazır' : 'Modeller yükleniyor…', services.ready)}
        {row('Embedding', services.embedding_model)}
        {row('Reranker', services.reranker_model ?? 'kapalı')}
        {row('LLM', `${services.llm_provider} · ${services.llm_model}`, services.llm_available)}
        {!services.llm_available && row('LLM durumu', services.llm_status)}
        {row('Parçalama', services.chunking_strategy === 'legal' ? 'Madde bazlı (mevzuata duyarlı)' : 'Sabit boyutlu')}
        {row('Vektör / BM25', `${services.vector_count ?? '—'} / ${services.bm25_count ?? '—'}`)}
      </div>
    </Card>
  )
}

export function SchedulerCard({ jobs }: { jobs: SchedulerJob[] | undefined }) {
  return (
    <Card title="Zamanlayıcı" icon={<CalendarClock size={16} />}>
      {!jobs || jobs.length === 0 ? (
        <p className="text-sm text-slate-500">Zamanlayıcı kapalı.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {jobs.map((job) => (
            <li key={job.id} className="rounded-xl bg-slate-50 px-3 py-2 dark:bg-arel-800/40">
              <p className="text-sm font-medium text-slate-800 dark:text-slate-100">{job.name}</p>
              <p className="text-xs text-slate-500 dark:text-slate-400" title={formatDateTime(job.next_run)}>
                Sonraki çalışma: <span className="font-semibold text-arel-600 dark:text-gold-300">{relativeTime(job.next_run)}</span>
                {' · '}
                {formatDateTime(job.next_run)}
              </p>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}
