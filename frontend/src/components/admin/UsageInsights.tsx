import { useEffect, useRef, useState } from 'react'
import { Table2, BarChart3 } from 'lucide-react'
import clsx from 'clsx'
import type { Insights, UsageDay } from '../../api/types'
import { formatNumber } from '../../lib/format'

// Seriler sabit sırada (kategorik yuva 1-3): renk varlığı izler, sıralamayı değil.
const SERIES: { key: keyof Pick<UsageDay, 'answered' | 'not_answered' | 'smalltalk'>; label: string; color: string }[] = [
  { key: 'answered', label: 'Cevaplanan', color: 'var(--viz-series-1)' },
  { key: 'not_answered', label: 'Belgelerde bulunamayan', color: 'var(--viz-series-2)' },
  { key: 'smalltalk', label: 'Sohbet', color: 'var(--viz-series-3)' },
]
const RANGES = [7, 14, 30]
const MONTHS = ['Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara']
const dayLabel = (iso: string) => {
  const [, m, d] = iso.split('-').map(Number)
  return `${d} ${MONTHS[m - 1]}`
}
const pct = (value: number | null) => (value === null ? '—' : `%${Math.round(value * 100)}`)

function niceMax(value: number): number {
  if (value <= 4) return 4
  const step = 10 ** Math.floor(Math.log10(value))
  for (const m of [1, 2, 2.5, 5, 10]) if (value <= m * step) return m * step
  return 10 * step
}

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  return { ref, width }
}

/** Günlük soru sayıları: yığılmış sütunlar (cevaplanan / bulunamayan / sohbet). */
function DailyChart({ days }: { days: UsageDay[] }) {
  const { ref, width } = useWidth<HTMLDivElement>()
  const [active, setActive] = useState<number | null>(null)
  const height = 200
  const margin = { top: 18, right: 8, bottom: 24, left: 30 }
  const plotW = Math.max(width - margin.left - margin.right, 0)
  const plotH = height - margin.top - margin.bottom
  const totals = days.map((d) => d.questions)
  const max = niceMax(Math.max(...totals, 0))
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(max * f))
  const slot = days.length ? plotW / days.length : 0
  const barW = Math.max(Math.min(24, slot - 6), 3)
  const labelEvery = Math.max(1, Math.ceil(days.length / Math.max(plotW / 52, 1)))
  const peak = totals.indexOf(Math.max(...totals))
  const y = (v: number) => margin.top + plotH - (v / max) * plotH

  return (
    <div ref={ref} className="relative">
      {width > 0 && (
        <svg width={width} height={height} role="img" aria-label="Günlük soru sayıları grafiği">
          {ticks.map((t) => (
            <g key={t}>
              <line x1={margin.left} x2={width - margin.right} y1={y(t)} y2={y(t)}
                stroke={t === 0 ? 'var(--viz-baseline)' : 'var(--viz-grid)'} strokeWidth={1} />
              <text x={margin.left - 6} y={y(t)} dy="0.32em" textAnchor="end" fontSize={10.5}
                fill="var(--viz-text-muted)" style={{ fontVariantNumeric: 'tabular-nums' }}>
                {formatNumber(t)}
              </text>
            </g>
          ))}
          {days.map((day, i) => {
            const cx = margin.left + slot * i + slot / 2
            const x = cx - barW / 2
            let base = margin.top + plotH
            const values = SERIES.map((s) => day[s.key])
            const topIndex = values.reduce((acc, v, k) => (v > 0 ? k : acc), -1)
            return (
              <g key={day.date} opacity={active === null || active === i ? 1 : 0.45}>
                {SERIES.map((series, k) => {
                  const value = values[k]
                  if (!value) return null
                  const full = (value / max) * plotH
                  const h = k === topIndex ? full : Math.max(full - 2, 1) // 2px zemin aralığı
                  const top = base - full
                  base = top
                  if (k === topIndex) {
                    const r = Math.min(4, h, barW / 2)
                    const d = `M${x},${top + h} V${top + r} Q${x},${top} ${x + r},${top} H${x + barW - r} ` +
                      `Q${x + barW},${top} ${x + barW},${top + r} V${top + h} Z`
                    return <path key={series.key} d={d} fill={series.color} />
                  }
                  return <rect key={series.key} x={x} y={top + (full - h)} width={barW} height={h} fill={series.color} />
                })}
                {i === peak && day.questions > 0 && (
                  <text x={cx} y={y(day.questions) - 5} textAnchor="middle" fontSize={11} fontWeight={600}
                    className="fill-slate-700 dark:fill-slate-200">
                    {day.questions}
                  </text>
                )}
                {i % labelEvery === 0 && (
                  <text x={cx} y={height - 6} textAnchor="middle" fontSize={10.5} fill="var(--viz-text-muted)">
                    {dayLabel(day.date)}
                  </text>
                )}
                <rect
                  x={margin.left + slot * i}
                  y={margin.top}
                  width={slot}
                  height={plotH}
                  fill="transparent"
                  tabIndex={0}
                  role="button"
                  aria-label={`${dayLabel(day.date)}: ${day.questions} soru`}
                  onPointerEnter={() => setActive(i)}
                  onPointerLeave={() => setActive(null)}
                  onFocus={() => setActive(i)}
                  onBlur={() => setActive(null)}
                  className="outline-none"
                />
              </g>
            )
          })}
        </svg>
      )}
      {active !== null && days[active] && (
        <div
          className="pointer-events-none absolute top-1 z-10 w-44 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg dark:border-arel-700 dark:bg-arel-900"
          style={
            // İpucu, sütunu örtmemesi için sütunun yanında durur (sağ yarıda solunda, sol yarıda sağında)
            margin.left + slot * active + slot / 2 > width / 2
              ? { right: width - (margin.left + slot * active + slot / 2 - barW / 2 - 8) }
              : { left: margin.left + slot * active + slot / 2 + barW / 2 + 8 }
          }
        >
          <p className="mb-1 font-semibold text-slate-800 dark:text-slate-100">
            {dayLabel(days[active].date)} · {days[active].questions} soru
          </p>
          {SERIES.map((s) => (
            <p key={s.key} className="flex items-center gap-2 text-slate-500 dark:text-slate-400">
              <span className="inline-block h-0.5 w-3 rounded" style={{ background: s.color }} />
              <b className="text-slate-800 dark:text-slate-100">{days[active][s.key]}</b> {s.label}
            </p>
          ))}
        </div>
      )}
    </div>
  )
}

function DailyTable({ days }: { days: UsageDay[] }) {
  return (
    <div className="thin-scroll max-h-64 overflow-y-auto">
      <table className="w-full text-left text-xs">
        <thead className="sticky top-0 bg-white text-slate-500 dark:bg-arel-900">
          <tr>
            <th className="py-1.5 pr-2 font-semibold">Gün</th>
            <th className="py-1.5 pr-2 text-right font-semibold">Soru</th>
            {SERIES.map((s) => (
              <th key={s.key} className="py-1.5 pr-2 text-right font-semibold">{s.label}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100 dark:divide-arel-800" style={{ fontVariantNumeric: 'tabular-nums' }}>
          {[...days].reverse().map((d) => (
            <tr key={d.date}>
              <td className="py-1 pr-2">{dayLabel(d.date)}</td>
              <td className="py-1 pr-2 text-right font-semibold">{d.questions}</td>
              {SERIES.map((s) => (
                <td key={s.key} className="py-1 pr-2 text-right">{d[s.key]}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Tile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-xl border border-slate-200 px-3 py-2.5 dark:border-arel-800">
      <p className="text-[11.5px] text-slate-500 dark:text-slate-400">{label}</p>
      <p className="mt-0.5 text-2xl font-semibold text-slate-900 dark:text-white">{value}</p>
      {hint && <p className="text-[11px] text-slate-400">{hint}</p>}
    </div>
  )
}

interface Props {
  data: Insights | null
  days: number
  onDaysChange: (days: number) => void
}

/** Yönetim paneli "Kullanım" sekmesi. */
export function UsageInsights({ data, days, onDaysChange }: Props) {
  const [asTable, setAsTable] = useState(false)
  const t = data?.totals
  const topicMax = Math.max(...(data?.topics.map((x) => x.count) ?? [0]), 1)

  return (
    <div className={clsx('viz-root flex flex-col gap-4', !data && 'opacity-60')}>
      <div className="flex items-center gap-1" role="group" aria-label="Dönem">
        {RANGES.map((range) => (
          <button
            key={range}
            type="button"
            onClick={() => onDaysChange(range)}
            aria-pressed={days === range}
            className={clsx(
              'rounded-lg px-3 py-1 text-xs font-medium transition',
              days === range
                ? 'bg-arel-700 text-white dark:bg-gold-500 dark:text-arel-950'
                : 'text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-arel-800',
            )}
          >
            Son {range} gün
          </button>
        ))}
      </div>

      <div className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-6">
        <Tile label="Soru" value={formatNumber(t?.questions)} hint={t ? `${formatNumber(t.university_questions)} üniversite sorusu` : undefined} />
        <Tile label="Oturum" value={formatNumber(t?.sessions)} />
        <Tile label="Bulunamayan" value={pct(t?.not_answered_rate ?? null)} hint={t ? `${t.not_answered} soru` : undefined} />
        <Tile label="Memnuniyet" value={pct(t?.satisfaction ?? null)} hint={t ? `👍 ${t.feedback_up} · 👎 ${t.feedback_down}` : undefined} />
        <Tile
          label="Ortanca cevap süresi"
          value={t?.median_latency_ms ? `${(t.median_latency_ms / 1000).toFixed(1)} sn` : '—'}
        />
        <Tile label="Engellenen deneme" value={formatNumber(t?.blocked ?? 0)} hint="güvenlik filtresi" />
      </div>

      <div className="grid gap-4 lg:grid-cols-5">
        <section className="lg:col-span-3">
          <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1">
            <h3 className="text-sm font-bold text-slate-800 dark:text-slate-100">Günlük sorular</h3>
            <ul className="flex flex-wrap gap-x-3 gap-y-1 text-[11.5px] text-slate-600 dark:text-slate-300" aria-label="Lejant">
              {SERIES.map((s) => (
                <li key={s.key} className="flex items-center gap-1.5">
                  <span className="inline-block h-2.5 w-2.5 rounded-[3px]" style={{ background: s.color }} />
                  {s.label}
                </li>
              ))}
            </ul>
            <button
              type="button"
              onClick={() => setAsTable((v) => !v)}
              className="ml-auto inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-arel-800"
              aria-pressed={asTable}
            >
              {asTable ? <BarChart3 size={13} /> : <Table2 size={13} />} {asTable ? 'Grafik' : 'Tablo'}
            </button>
          </div>
          {data ? (asTable ? <DailyTable days={data.daily} /> : <DailyChart days={data.daily} />) : <div className="h-[200px]" />}
        </section>

        <section className="lg:col-span-2">
          <h3 className="mb-2 text-sm font-bold text-slate-800 dark:text-slate-100">En çok sorulan konular</h3>
          {data && data.topics.length === 0 && <p className="text-xs text-slate-400">Bu dönemde soru yok.</p>}
          <ul className="flex flex-col gap-1.5">
            {data?.topics.slice(0, 9).map((topic) => (
              <li key={topic.topic} className="grid grid-cols-[minmax(0,9.5rem)_1fr] items-center gap-2 text-xs">
                <span className="truncate text-slate-600 dark:text-slate-300" title={topic.topic}>{topic.topic}</span>
                <span className="flex items-center gap-1.5">
                  <span
                    className="h-3.5 rounded-r-[4px]"
                    style={{ width: `${(topic.count / topicMax) * 82}%`, background: 'var(--viz-series-1)', minWidth: 3 }}
                    title={`${topic.topic}: ${topic.count}`}
                  />
                  <span className="font-semibold text-slate-700 dark:text-slate-200">{topic.count}</span>
                </span>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  )
}
