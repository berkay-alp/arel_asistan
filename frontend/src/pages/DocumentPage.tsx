import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowLeft,
  CalendarDays,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  History,
  Link2,
  ListTree,
  MessageSquareText,
  Search,
  TriangleAlert,
} from 'lucide-react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import clsx from 'clsx'
import { api, ApiError } from '../api/client'
import type { LibraryDocument, LibrarySection, SectionChange } from '../api/types'
import { StatusNote, SummaryText } from '../components/ChangeSummary'
import { TypeBadge } from '../components/TypeBadge'
import { foldTr, highlight, queryTerms, type Segment } from '../lib/fold'
import { formatDate } from '../lib/format'

interface RenderedSection {
  section: LibrarySection
  segments: (Segment & { ordinal?: number })[]
  /** Bölüm (ör. "DÖRDÜNCÜ BÖLÜM – ...") bu maddeyle başlıyorsa üstünde başlık gösterilir. */
  showPart: boolean
}

function sectionLabel(section: LibrarySection): string {
  if (section.kind === 'madde' && section.number) {
    // "Geçici 1" -> "Geçici Madde 1" (kaynak etiketleriyle aynı biçim)
    const special = /^(Geçici|Ek)\s+(.+)$/i.exec(section.number)
    return special ? `${special[1]} Madde ${special[2]}` : `Madde ${section.number}`
  }
  return section.title
}

function askQuestion(doc: LibraryDocument, section: LibrarySection): string {
  if (section.kind === 'madde' && section.number) {
    return `${doc.short_title} ${sectionLabel(section)}${section.title ? ` (${section.title})` : ''} ne diyor? Kısaca açıklar mısın?`
  }
  return `${doc.short_title} belgesinin "${section.title}" bölümünde neler anlatılıyor?`
}

/** Bir belgeyi madde madde okuma: içindekiler, belge içinde arama ve vurgulama, maddeye bağlantı, asistana sorma. */
export function DocumentPage() {
  const { id } = useParams()
  const [params, setParams] = useSearchParams()
  const location = useLocation()
  const navigate = useNavigate()
  const [doc, setDoc] = useState<LibraryDocument | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [query, setQuery] = useState(params.get('ara') ?? '')
  // null: henüz gezinilmedi; sayaç bağlantıdaki maddenin (ya da belgenin) ilk eşleşmesinden başlar
  const [current, setCurrent] = useState<number | null>(null)
  const [active, setActive] = useState<string | null>(null)
  const [copied, setCopied] = useState<string | null>(null)
  const [diffOpen, setDiffOpen] = useState<string | null>(null)
  // İçindekiler geniş ekranda açık, telefonda kapalı başlar (kullanıcı açıp kapatabilir)
  const [tocOpen] = useState(() => window.matchMedia('(min-width: 1024px)').matches)
  const contentRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let cancelled = false
    api
      .libraryDocument(Number(id))
      .then((data) => !cancelled && setDoc(data))
      .catch((err) => !cancelled && setError(err instanceof ApiError && err.status === 404
        ? 'Bu belge kütüphanede bulunamadı.' : 'Belge yüklenemedi.'))
    return () => {
      cancelled = true
    }
  }, [id])

  // Çok kelimeli aramada ifade belgede aynen geçiyorsa yalnızca ifade vurgulanır ("kayıt dondurma"), yoksa kelimeler
  const terms = useMemo(() => {
    const words = queryTerms(query)
    const phrase = words.join(' ')
    const phraseFound = words.length > 1 && (doc?.sections ?? []).some((s) => foldTr(s.text).includes(phrase))
    return phraseFound ? [phrase] : words
  }, [query, doc])
  const { rendered, total } = useMemo(() => {
    let ordinal = 0
    let lastPart: string | null = null
    const out: RenderedSection[] = []
    for (const section of doc?.sections ?? []) {
      const showPart = section.kind === 'madde' && Boolean(section.part) && section.part !== lastPart
      if (section.kind === 'madde') lastPart = section.part
      const segments: RenderedSection['segments'] = []
      for (const segment of highlight(section.text, terms)) {
        segments.push(segment.match ? { ...segment, ordinal: ordinal++ } : segment)
      }
      out.push({ section, showPart, segments })
    }
    return { rendered: out, total: ordinal }
  }, [doc, terms])

  // Kullanıcı eşleşmeler arasında gezinmedikçe sayfa kaydırılmaz (bağlantıdaki madde açık kalsın)
  const navigatedRef = useRef(false)
  const hashKey = decodeURIComponent(location.hash.slice(1))
  // Bağlantıdaki maddeden itibaren ilk eşleşme (yoksa belgenin ilk eşleşmesi)
  const anchorMatch = useMemo(() => {
    const start = Math.max(rendered.findIndex((r) => r.section.key === hashKey), 0)
    for (const { segments } of rendered.slice(start)) {
      const hit = segments.find((s) => s.match)
      if (hit?.ordinal !== undefined) return hit.ordinal
    }
    return 0
  }, [rendered, hashKey])
  const shownIndex = total ? Math.min(current ?? anchorMatch, total - 1) : -1

  // Bağlantıdaki maddeye (#madde-25) git ve kısa süre vurgula
  useEffect(() => {
    if (!doc || !hashKey) return
    const target = document.getElementById(hashKey)
    if (!target) return
    target.scrollIntoView({ block: 'start' })
    target.classList.add('flash-target')
    const timer = setTimeout(() => target.classList.remove('flash-target'), 2200)
    return () => clearTimeout(timer)
  }, [doc, hashKey])

  // Arama eşleşmeleri arasında gezinme
  useEffect(() => {
    if (shownIndex < 0 || !navigatedRef.current) return
    const mark = contentRef.current?.querySelector(`[data-match="${shownIndex}"]`)
    mark?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }, [shownIndex])

  // İçindekilerde okunmakta olan bölüm
  useEffect(() => {
    if (!doc) return
    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)
        if (visible[0]) setActive(visible[0].target.id)
      },
      { rootMargin: '-120px 0px -65% 0px' },
    )
    contentRef.current?.querySelectorAll('section[data-section]').forEach((el) => observer.observe(el))
    return () => observer.disconnect()
  }, [doc])

  const updateQuery = (value: string) => {
    navigatedRef.current = true
    setQuery(value)
    setCurrent(null)
    const next = new URLSearchParams(params)
    if (queryTerms(value).length) next.set('ara', value)
    else next.delete('ara')
    setParams(next, { replace: true, preventScrollReset: true })
  }
  const step = (delta: number) => {
    navigatedRef.current = true
    if (total) setCurrent((total + shownIndex + delta) % total)
  }

  const copyLink = async (key: string) => {
    const url = `${window.location.origin}/kutuphane/${id}#${key}`
    try {
      await navigator.clipboard.writeText(url)
    } catch {
      /* pano izni yok: adres çubuğundan kopyalanabilir */
    }
    window.history.replaceState(null, '', `#${key}`)
    setCopied(key)
    setTimeout(() => setCopied(null), 1600)
  }

  if (error) {
    return (
      <main className="mx-auto max-w-3xl px-4 py-10 text-center">
        <p className="text-slate-600 dark:text-slate-300">{error}</p>
        <Link to="/kutuphane" className="mt-3 inline-flex items-center gap-1 text-sm font-semibold text-arel-700 dark:text-gold-300">
          <ArrowLeft size={15} /> Kütüphaneye dön
        </Link>
      </main>
    )
  }
  if (!doc) return <p className="p-8 text-center text-sm text-slate-500">Yükleniyor…</p>

  const toc = doc.sections.filter((s) => s.kind !== 'metin' || doc.sections.length <= 60)

  return (
    <main className="mx-auto w-full max-w-6xl px-3 pb-10 pt-4 sm:px-6">
      <Link to="/kutuphane" className="inline-flex items-center gap-1 text-[13px] font-semibold text-slate-500 hover:text-arel-700 dark:text-slate-400 dark:hover:text-gold-300">
        <ArrowLeft size={15} /> Kütüphane
      </Link>
      <header className="mt-2">
        <div className="flex flex-wrap items-center gap-2">
          <TypeBadge type={doc.source_type} />
          {doc.program && (
            <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-600 dark:bg-arel-800 dark:text-slate-300">
              {doc.program}
            </span>
          )}
          <span className="text-xs text-slate-500 dark:text-slate-400">
            {doc.articles ? `${doc.articles} madde` : `${doc.sections.length} bölüm`}
            {doc.last_changed_at && ` · son değişiklik ${formatDate(doc.last_changed_at)}`}
          </span>
        </div>
        <h1 className="mt-1.5 text-xl font-bold leading-snug tracking-tight text-arel-800 sm:text-2xl dark:text-white">{doc.title}</h1>
        <a href={doc.url} target="_blank" rel="noreferrer" className="mt-1 inline-flex items-center gap-1 text-[12.5px] text-slate-500 hover:text-arel-700 dark:text-slate-400 dark:hover:text-gold-300">
          Orijinal belge <ExternalLink size={12} />
        </a>
      </header>

      <div className="sticky top-14 z-20 -mx-3 mt-3 border-b border-slate-200 bg-slate-50/95 px-3 py-2 backdrop-blur sm:-mx-6 sm:px-6 dark:border-arel-800 dark:bg-arel-950/95">
        <div className="flex items-center gap-2">
          <label className="relative min-w-0 flex-1 sm:max-w-md">
            <Search size={15} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              value={query}
              onChange={(e) => updateQuery(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && step(e.shiftKey ? -1 : 1)}
              placeholder="Bu belgede ara"
              className="w-full rounded-lg border border-slate-200 bg-white py-1.5 pl-8 pr-3 text-sm outline-none focus:border-arel-400 focus:ring-2 focus:ring-arel-100 dark:border-arel-700 dark:bg-arel-900 dark:text-slate-100"
              aria-label="Bu belgede ara"
            />
          </label>
          {terms.length > 0 && (
            <>
              <span className="whitespace-nowrap text-xs text-slate-500 dark:text-slate-400" aria-live="polite">
                {total ? `${shownIndex + 1} / ${total}` : 'eşleşme yok'}
              </span>
              <button type="button" onClick={() => step(-1)} disabled={!total} className="rounded-lg p-1.5 text-slate-500 hover:bg-white disabled:opacity-40 dark:hover:bg-arel-800" aria-label="Önceki eşleşme">
                <ChevronUp size={16} />
              </button>
              <button type="button" onClick={() => step(1)} disabled={!total} className="rounded-lg p-1.5 text-slate-500 hover:bg-white disabled:opacity-40 dark:hover:bg-arel-800" aria-label="Sonraki eşleşme">
                <ChevronDown size={16} />
              </button>
            </>
          )}
        </div>
      </div>

      <div className="mt-4 grid gap-6 lg:grid-cols-[260px_minmax(0,1fr)]">
        <aside className="lg:sticky lg:top-[7.75rem] lg:max-h-[calc(100dvh-8.5rem)] lg:self-start lg:overflow-y-auto thin-scroll">
          <details className="group rounded-xl border border-slate-200 bg-white p-3 lg:border-0 lg:bg-transparent lg:p-0 dark:border-arel-800 dark:bg-arel-900/60 lg:dark:bg-transparent" open={tocOpen}>
            <summary className="flex cursor-pointer items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-500 lg:pointer-events-none dark:text-slate-400">
              <ListTree size={14} /> İçindekiler <span className="font-normal normal-case">({toc.length})</span>
            </summary>
            <nav className="mt-2 flex max-h-72 flex-col gap-0.5 overflow-y-auto lg:max-h-none" aria-label="İçindekiler">
              {toc.map((section) => (
                <a
                  key={section.key}
                  href={`#${section.key}`}
                  onClick={(e) => {
                    e.preventDefault()
                    document.getElementById(section.key)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
                    window.history.replaceState(null, '', `#${section.key}`)
                  }}
                  className={clsx(
                    'rounded-lg px-2 py-1 text-[12.5px] leading-snug transition',
                    active === section.key
                      ? 'bg-arel-50 font-semibold text-arel-700 dark:bg-arel-800/70 dark:text-gold-200'
                      : 'text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-arel-800/50',
                  )}
                >
                  {section.kind === 'madde' && section.number ? (
                    <>
                      <span className="font-semibold">{sectionLabel(section)}</span>
                      {section.title && <span className="text-slate-500 dark:text-slate-400"> · {section.title}</span>}
                    </>
                  ) : (
                    section.title
                  )}
                </a>
              ))}
            </nav>
          </details>
        </aside>

        <div ref={contentRef} className="min-w-0">
          {doc.source_type === 'el_kitabi' && (
            <p className="mb-4 flex items-start gap-2 rounded-xl bg-amber-50 px-3 py-2 text-[12.5px] text-amber-800 dark:bg-amber-900/30 dark:text-amber-200">
              <TriangleAlert size={15} className="mt-0.5 shrink-0" />
              Bu metin PDF'ten otomatik çıkarıldı; sayfa düzeni bozulmuş olabilir. Asıl biçim için orijinal belgeye bakın.
            </p>
          )}
          {doc.events.length >= 3 && (
            <section className="mb-6 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm dark:border-arel-800 dark:bg-arel-900/60">
              <h2 className="flex items-center gap-1.5 border-b border-slate-200 px-4 py-2.5 text-sm font-bold text-slate-800 dark:border-arel-800 dark:text-slate-100">
                <CalendarDays size={15} className="text-gold-600" /> Takvimdeki etkinlikler ({doc.events.length})
              </h2>
              <div className="thin-scroll max-h-[28rem] overflow-y-auto">
                <table className="w-full text-left text-[13px]">
                  <tbody className="divide-y divide-slate-100 dark:divide-arel-800">
                    {doc.events.map((event) => (
                      <tr key={`${event.title}-${event.start}`} className={clsx(event.days_to_end < 0 && 'text-slate-400 dark:text-slate-500')}>
                        <td className="px-4 py-1.5">
                          <Highlight segments={highlight(event.title, terms)} />
                          {event.semester && <span className="block text-[11px] text-slate-400">{event.semester}</span>}
                        </td>
                        <td className="whitespace-nowrap px-4 py-1.5 text-right" style={{ fontVariantNumeric: 'tabular-nums' }}>
                          {event.label}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <div className="flex flex-col gap-3">
            {rendered.map(({ section, segments, showPart }) => {
              const change = doc.changed_sections?.[section.key]
              return (
                <Fragment key={section.key}>
                  {showPart && (
                    <h2 className="mt-3 text-[11.5px] font-bold uppercase tracking-wide text-gold-700 dark:text-gold-300">{section.part}</h2>
                  )}
                  <section
                    id={section.key}
                    data-section
                    className="group scroll-mt-32 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition dark:border-arel-800 dark:bg-arel-900/60"
                  >
                    <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                      <h3 className="text-[14.5px] font-bold text-arel-800 dark:text-white">
                        {sectionLabel(section)}
                        {section.kind === 'madde' && section.title && (
                          <span className="font-semibold text-slate-600 dark:text-slate-300"> · {section.title}</span>
                        )}
                      </h3>
                      {change && <ChangeBadge change={change} />}
                      <div className="ml-auto flex items-center gap-0.5 opacity-80 transition group-hover:opacity-100">
                        {change?.kind === 'modified' && change.changes.length > 0 && (
                          <button
                            type="button"
                            onClick={() => setDiffOpen(diffOpen === section.key ? null : section.key)}
                            className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11.5px] font-semibold text-gold-700 transition hover:bg-gold-50 dark:text-gold-200 dark:hover:bg-arel-800"
                            aria-expanded={diffOpen === section.key}
                          >
                            <History size={13} /> {diffOpen === section.key ? 'Farkı gizle' : 'Önceki hâli'}
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => navigate(`/?soru=${encodeURIComponent(askQuestion(doc, section))}`)}
                          className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11.5px] font-semibold text-arel-700 transition hover:bg-arel-50 dark:text-gold-200 dark:hover:bg-arel-800"
                          title="Bu bölümü asistana sor"
                        >
                          <MessageSquareText size={13} /> Asistana sor
                        </button>
                        <button
                          type="button"
                          onClick={() => void copyLink(section.key)}
                          className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11.5px] font-medium text-slate-500 transition hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-arel-800"
                          title="Bu bölümün bağlantısını kopyala"
                        >
                          <Link2 size={13} /> {copied === section.key ? 'Kopyalandı' : 'Bağlantı'}
                        </button>
                      </div>
                    </div>
                    {change?.kind === 'modified' && diffOpen === section.key && <ChangeDetails change={change} />}
                    <p className="mt-2 whitespace-pre-line break-words text-[14px] leading-relaxed text-slate-700 dark:text-slate-200">
                      <Highlight segments={segments} current={shownIndex} />
                    </p>
                  </section>
                </Fragment>
              )
            })}
          </div>

          {(doc.summaries?.length || doc.changes.length > 0) && (
            <section className="mt-6 rounded-2xl border border-slate-200 bg-white p-4 text-[13px] dark:border-arel-800 dark:bg-arel-900/60">
              <h2 className="text-sm font-bold text-slate-800 dark:text-slate-100">Değişiklik geçmişi</h2>
              {doc.summaries?.length ? (
                <ul className="mt-2 flex flex-col gap-3">
                  {doc.summaries.map((item) => (
                    <li key={item.id}>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-slate-700 dark:text-slate-200">{formatDate(item.created_at)}</span>
                        <StatusNote item={item} />
                      </div>
                      <SummaryText text={item.summary} className="mt-0.5 text-slate-600 dark:text-slate-300" />
                    </li>
                  ))}
                </ul>
              ) : (
                <ul className="mt-2 flex flex-col gap-1 text-slate-600 dark:text-slate-300">
                  {doc.changes.map((change, i) => (
                    <li key={i}>
                      <span className="font-semibold">{formatDate(change.created_at)}</span> · {change.change_type}
                      {change.detail && <span className="text-slate-500"> — {change.detail}</span>}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}
        </div>
      </div>
    </main>
  )
}

/** Son 30 günde değişen veya eklenen maddenin rozeti. */
function ChangeBadge({ change }: { change: SectionChange }) {
  return (
    <span
      className={clsx(
        'rounded-full px-2 py-0.5 text-[10.5px] font-bold',
        change.kind === 'added'
          ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-200'
          : 'bg-gold-100 text-gold-700 dark:bg-gold-700/30 dark:text-gold-200',
      )}
      title={change.simulated ? 'Değişiklik simülasyonu (test)' : undefined}
    >
      {change.kind === 'added' ? 'Yeni madde' : 'Değişti'} · {formatDate(change.date)}
      {change.simulated && ' · test'}
    </span>
  )
}

/** Değişen cümlelerin önceki ve yeni hâli. */
function ChangeDetails({ change }: { change: SectionChange }) {
  return (
    <div className="mt-2 flex flex-col gap-2 rounded-xl border border-gold-200 bg-gold-50/50 p-2.5 text-[12.5px] leading-snug dark:border-gold-700/40 dark:bg-gold-700/10">
      {change.changes.map((c, i) => (
        <div key={i} className="grid gap-1.5 sm:grid-cols-2">
          <p className="rounded-lg bg-rose-50 px-2 py-1.5 text-rose-900 dark:bg-rose-900/30 dark:text-rose-100">
            <span className="mr-1 font-bold">Önce:</span>
            {c.before ?? <span className="italic opacity-70">(yoktu)</span>}
          </p>
          <p className="rounded-lg bg-emerald-50 px-2 py-1.5 text-emerald-900 dark:bg-emerald-900/30 dark:text-emerald-100">
            <span className="mr-1 font-bold">Sonra:</span>
            {c.after ?? <span className="italic opacity-70">(kaldırıldı)</span>}
          </p>
        </div>
      ))}
    </div>
  )
}

function Highlight({ segments, current = -1 }: { segments: (Segment & { ordinal?: number })[]; current?: number }) {
  return (
    <>
      {segments.map((s, i) =>
        s.match ? (
          <mark
            key={i}
            data-match={s.ordinal}
            className={clsx(
              'rounded px-0.5 text-inherit',
              s.ordinal === current ? 'bg-gold-400 ring-2 ring-gold-500 dark:bg-gold-500/80' : 'bg-gold-200/80 dark:bg-gold-600/40',
            )}
          >
            {s.text}
          </mark>
        ) : (
          <Fragment key={i}>{s.text}</Fragment>
        ),
      )}
    </>
  )
}
