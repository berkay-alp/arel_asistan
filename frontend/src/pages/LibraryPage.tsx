import { useEffect, useMemo, useState } from 'react'
import { BookMarked, ChevronRight, FileClock, Library, Search, Star } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import clsx from 'clsx'
import { api } from '../api/client'
import type { LibraryItem, LibraryList, LibrarySearchResult } from '../api/types'
import { ChangeSummaryCard } from '../components/ChangeSummary'
import { TypeBadge } from '../components/TypeBadge'
import { highlight, phraseOrWords, queryTerms } from '../lib/fold'
import { formatDate } from '../lib/format'

function Highlighted({ text, terms }: { text: string; terms: string[] }) {
  return (
    <>
      {highlight(text, phraseOrWords(text, terms)).map((s, i) =>
        s.match ? (
          <mark key={i} className="rounded bg-gold-200/80 px-0.5 text-inherit dark:bg-gold-600/40">
            {s.text}
          </mark>
        ) : (
          <span key={i}>{s.text}</span>
        ),
      )}
    </>
  )
}

function DocCard({ item }: { item: LibraryItem }) {
  return (
    <Link
      to={`/kutuphane/${item.id}`}
      className="group flex flex-col gap-1.5 rounded-xl border border-slate-200 bg-white p-3 shadow-sm transition hover:-translate-y-0.5 hover:border-gold-400 hover:shadow-md dark:border-arel-800 dark:bg-arel-900/60 dark:hover:border-gold-500/60"
    >
      <div className="flex flex-wrap items-center gap-1.5">
        <TypeBadge type={item.source_type} />
        {item.program && (
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10.5px] font-semibold text-slate-600 dark:bg-arel-800 dark:text-slate-300">
            {item.program}
          </span>
        )}
      </div>
      <span className="line-clamp-2 text-[13.5px] font-semibold leading-snug text-slate-800 group-hover:text-arel-700 dark:text-slate-100 dark:group-hover:text-gold-200">
        {item.short_title}
      </span>
      <span className="mt-auto text-[11.5px] text-slate-500 dark:text-slate-400">
        {item.articles ? `${item.articles} madde` : 'Metin'}
        {item.last_changed_at && ` · güncellendi ${formatDate(item.last_changed_at)}`}
      </span>
    </Link>
  )
}

/** Yönetmelik kütüphanesi: asistanın kullandığı belgeleri türüne göre gezme ve metin içinde arama. */
export function LibraryPage() {
  const [params, setParams] = useSearchParams()
  const [data, setData] = useState<LibraryList | null>(null)
  const [failed, setFailed] = useState(false)
  const [query, setQuery] = useState(params.get('ara') ?? '')
  const [type, setType] = useState<string>('all')
  const [search, setSearch] = useState<{ query: string; results: LibrarySearchResult[] } | null>(null)
  const trimmed = query.trim()
  const terms = useMemo(() => queryTerms(trimmed), [trimmed])

  useEffect(() => {
    api.library().then(setData, () => setFailed(true))
  }, [])

  useEffect(() => {
    if (terms.length === 0) return
    const controller = new AbortController()
    const timer = setTimeout(() => {
      api.librarySearch(trimmed, controller.signal).then(setSearch, () => undefined)
      setParams({ ara: trimmed }, { replace: true })
    }, 300)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [trimmed, terms.length, setParams])

  const items = useMemo(() => data?.items ?? [], [data])
  const counts = useMemo(() => {
    const out: Record<string, number> = {}
    for (const item of items) out[item.source_type] = (out[item.source_type] ?? 0) + 1
    return out
  }, [items])
  const visible = items.filter((item) => type === 'all' || item.source_type === type)
  const byId = new Map(items.map((item) => [item.id, item]))
  const featured = (data?.featured ?? []).map((id) => byId.get(id)).filter((x): x is LibraryItem => Boolean(x))
  const searching = terms.length > 0
  const results = searching && search && search.query === trimmed
    ? search.results.filter((r) => type === 'all' || r.source_type === type)
    : null

  return (
    <main className="mx-auto w-full max-w-6xl px-3 py-5 sm:px-6">
      <div className="fade-in flex flex-col items-center text-center">
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-arel-800 dark:text-white">
          <Library size={24} className="text-gold-600 dark:text-gold-400" /> Yönetmelik kütüphanesi
        </h1>
        <p className="mt-1.5 max-w-2xl text-[14.5px] text-slate-600 dark:text-slate-300">
          Asistanın cevaplarında kullandığı {items.length || ''} belgeyi doğrudan okuyun: madde madde gezin, metin içinde
          arayın.
        </p>
        <label className="relative mt-4 w-full max-w-2xl">
          <Search size={18} className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            value={query}
            onChange={(e) => {
              setQuery(e.target.value)
              if (!queryTerms(e.target.value).length) setParams({}, { replace: true })
            }}
            placeholder="Belge adında veya metninde ara (ör. kayıt dondurma)"
            className="w-full rounded-2xl border border-slate-200 bg-white py-3 pl-10 pr-4 text-[15px] shadow-sm outline-none transition focus:border-arel-400 focus:ring-2 focus:ring-arel-100 dark:border-arel-700 dark:bg-arel-900 dark:text-slate-100 dark:focus:border-gold-500 dark:focus:ring-gold-700/30"
            aria-label="Kütüphanede ara"
          />
        </label>
        <div className="mt-3 flex flex-wrap justify-center gap-1.5" role="radiogroup" aria-label="Belge türü">
          {[['all', 'Tümü', items.length] as const, ...Object.entries(data?.types ?? {}).map(([k, label]) => [k, label, counts[k] ?? 0] as const)].map(
            ([value, label, count]) => (
              <button
                key={value}
                type="button"
                role="radio"
                aria-checked={type === value}
                onClick={() => setType(value)}
                className={clsx(
                  'rounded-full border px-3 py-1 text-[12.5px] font-semibold transition',
                  type === value
                    ? 'border-arel-700 bg-arel-700 text-white dark:border-gold-500 dark:bg-gold-500 dark:text-arel-950'
                    : 'border-slate-200 bg-white text-slate-600 hover:border-gold-400 dark:border-arel-700 dark:bg-arel-900/60 dark:text-slate-300',
                )}
              >
                {label} <span className="font-normal opacity-75">{count}</span>
              </button>
            ),
          )}
        </div>
      </div>

      {failed && (
        <p className="mt-6 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:bg-rose-900/30 dark:text-rose-200">
          Kütüphane yüklenemedi. Uygulamanın çalıştığından emin olup sayfayı yenileyin.
        </p>
      )}
      {!data && !failed && <p className="mt-6 text-center text-sm text-slate-500">Yükleniyor…</p>}

      {searching ? (
        <section className="mt-6" aria-live="polite">
          {!results ? (
            <p className="text-center text-sm text-slate-500">Aranıyor…</p>
          ) : results.length === 0 ? (
            <p className="text-center text-sm text-slate-500">“{trimmed}” hiçbir belgede geçmiyor.</p>
          ) : (
            <>
              <p className="mb-3 text-sm text-slate-500 dark:text-slate-400">
                “{trimmed}” {results.length} belgede geçiyor{results.length === 25 ? ' (ilk 25)' : ''}.
              </p>
              <ul className="flex flex-col gap-3">
                {results.map((result) => (
                  <li key={result.id} className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm dark:border-arel-800 dark:bg-arel-900/60">
                    <Link to={`/kutuphane/${result.id}?ara=${encodeURIComponent(trimmed)}`} className="group flex flex-wrap items-center gap-2">
                      <TypeBadge type={result.source_type} />
                      <span className="text-[14.5px] font-semibold text-slate-800 group-hover:text-arel-700 dark:text-slate-100 dark:group-hover:text-gold-200">
                        <Highlighted text={result.short_title} terms={terms} />
                      </span>
                      {result.matches > 0 && (
                        <span className="text-xs text-slate-500 dark:text-slate-400">{result.matches} bölümde</span>
                      )}
                    </Link>
                    {result.hits.length > 0 && (
                      <ul className="mt-2 flex flex-col gap-1.5">
                        {result.hits.map((hit) => (
                          <li key={hit.key}>
                            <Link
                              to={`/kutuphane/${result.id}?ara=${encodeURIComponent(trimmed)}#${hit.key}`}
                              className="group flex gap-2 rounded-lg p-1.5 text-[13px] leading-snug transition hover:bg-slate-50 dark:hover:bg-arel-800/50"
                            >
                              <ChevronRight size={14} className="mt-0.5 shrink-0 text-gold-500" />
                              <span className="min-w-0">
                                <span className="font-semibold text-arel-700 dark:text-gold-200">
                                  {hit.number ? `Madde ${hit.number}` : hit.title}
                                  {hit.number && hit.title && ` · ${hit.title}`}
                                </span>{' '}
                                <span className="text-slate-600 dark:text-slate-300">
                                  <Highlighted text={hit.snippet} terms={terms} />
                                </span>
                              </span>
                            </Link>
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      ) : (
        data && (
          <div className="mt-6 flex flex-col gap-7">
            {type === 'all' && (data.recent_changes ?? []).length > 0 && (
              <section className="rounded-2xl border border-gold-300/60 bg-gold-50/50 p-3 dark:border-gold-600/40 dark:bg-gold-700/10">
                <h2 className="mb-1 flex items-center gap-1.5 px-1.5 text-sm font-bold text-slate-800 dark:text-slate-100">
                  <FileClock size={15} className="text-gold-600" /> Son değişiklikler
                </h2>
                <div className="grid gap-1 md:grid-cols-2">
                  {(data.recent_changes ?? []).map((item) => (
                    <ChangeSummaryCard key={item.id} item={item} compact />
                  ))}
                </div>
              </section>
            )}
            {type === 'all' && featured.length > 0 && (
              <section>
                <h2 className="mb-2.5 flex items-center gap-1.5 text-sm font-bold text-slate-800 dark:text-slate-100">
                  <Star size={15} className="text-gold-500" /> Sık başvurulanlar
                  <span className="font-normal text-slate-500 dark:text-slate-400">· cevaplarda en çok kaynak gösterilenler</span>
                </h2>
                <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                  {featured.map((item) => (
                    <DocCard key={item.id} item={item} />
                  ))}
                </div>
              </section>
            )}
            {Object.entries(data.types)
              .filter(([key]) => type === 'all' || key === type)
              .map(([key, label]) => {
                const group = visible.filter((item) => item.source_type === key)
                if (!group.length) return null
                return (
                  <section key={key}>
                    <h2 className="mb-2.5 flex items-center gap-1.5 text-sm font-bold text-slate-800 dark:text-slate-100">
                      <BookMarked size={15} className="text-arel-500 dark:text-gold-400" /> {label}
                      <span className="font-normal text-slate-500 dark:text-slate-400">{group.length}</span>
                    </h2>
                    <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                      {group.map((item) => (
                        <DocCard key={item.id} item={item} />
                      ))}
                    </div>
                  </section>
                )
              })}
          </div>
        )
      )}
    </main>
  )
}
