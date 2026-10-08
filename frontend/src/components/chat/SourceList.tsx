import { ExternalLink } from 'lucide-react'
import type { Source } from '../../api/types'
import type { SourceGroup } from '../../lib/citations'
import { locatorOf } from '../../lib/citations'

interface Props {
  groups: SourceGroup[]
  onOpen: (source: Source) => void
}

/** Cevabın altındaki sade, numaralı kaynak listesi: her belge bir satır, anılan maddeler tıklanabilir. */
export function SourceList({ groups, onOpen }: Props) {
  if (!groups.length) return null
  return (
    <div className="mt-3 border-t border-slate-100 pt-2.5 dark:border-arel-800">
      <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-400 dark:text-slate-500">
        Kaynaklar
      </p>
      <ol className="flex flex-col gap-1">
        {groups.map((group) => {
          const first = group.sources[0]
          const articleSources = group.sources.filter((s) => locatorOf(s) && group.locators.includes(locatorOf(s)!))
          return (
            <li key={group.key} className="group flex items-start gap-2 text-[13px] leading-snug">
              <span className="mt-px flex h-[18px] min-w-[18px] shrink-0 items-center justify-center rounded-full bg-arel-50 px-1 text-[10.5px] font-bold text-arel-700 ring-1 ring-arel-200 dark:bg-arel-800/70 dark:text-gold-200 dark:ring-arel-700">
                {group.n}
              </span>
              <div className="min-w-0 flex-1">
                <button
                  type="button"
                  onClick={() => onOpen(first)}
                  className="text-left font-medium text-slate-700 decoration-gold-400 underline-offset-2 hover:underline dark:text-slate-200"
                  aria-label={`${group.title} kaynağını aç`}
                >
                  {group.title}
                </button>
                {articleSources.length > 0 ? (
                  <span className="text-slate-400 dark:text-slate-500">
                    {' · '}
                    {articleSources.map((source, i) => (
                      <span key={source.chunk_id}>
                        {i > 0 && ', '}
                        <button
                          type="button"
                          onClick={() => onOpen(source)}
                          className="text-arel-600 hover:underline dark:text-gold-300"
                          title={source.article_title ?? undefined}
                        >
                          {locatorOf(source)}
                        </button>
                      </span>
                    ))}
                  </span>
                ) : (
                  group.date && <span className="text-slate-400 dark:text-slate-500"> · {group.date}</span>
                )}
              </div>
              {group.url && (
                <a
                  href={group.url}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-0.5 shrink-0 text-slate-300 transition hover:text-arel-600 dark:text-slate-600 dark:hover:text-gold-300"
                  title="Orijinal belgeyi aç"
                  aria-label={`${group.title} orijinal belgesini aç`}
                >
                  <ExternalLink size={13} />
                </a>
              )}
            </li>
          )
        })}
      </ol>
    </div>
  )
}
