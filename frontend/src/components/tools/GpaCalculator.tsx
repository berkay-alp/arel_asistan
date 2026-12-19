import { useMemo, useState } from 'react'
import { Award, CircleAlert, CircleCheck, Plus, Target, X } from 'lucide-react'
import clsx from 'clsx'
import type { Source, ToolRules } from '../../api/types'
import { computeGpa, formatTr, parseNumber, requiredTermAverage, type CourseRow } from '../../lib/calculators'
import { Field, RuleSource, inputClass, panelClass, selectClass } from './ui'

interface Props {
  grades: NonNullable<ToolRules['grades']>
  rules: ToolRules
  onOpenSource: (source: Source) => void
}

let nextId = 1
const emptyRow = (): CourseRow => ({ id: nextId++, name: '', akts: '', grade: '', previous: '' })

function GradeSelect({ value, onChange, options, placeholder, label }: {
  value: string
  onChange: (value: string) => void
  options: { letter: string; coefficient: number }[]
  placeholder: string
  label: string
}) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} className={selectClass} aria-label={label}>
      <option value="">{placeholder}</option>
      {options.map((o) => (
        <option key={o.letter} value={o.letter}>
          {o.letter} ({formatTr(o.coefficient)})
        </option>
      ))}
    </select>
  )
}

/** Not ortalaması hesaplayıcı: YNO ve GNO, tekrar edilen dersler, hedef ortalama; katsayılar yönetmelikten. */
export function GpaCalculator({ grades, rules, onOpenSource }: Props) {
  const [rows, setRows] = useState<CourseRow[]>(() => [emptyRow(), emptyRow(), emptyRow(), emptyRow()])
  const [previousGpa, setPreviousGpa] = useState('')
  const [previousCredits, setPreviousCredits] = useState('')
  const [target, setTarget] = useState('')

  const options = useMemo(
    () => [...grades.rows, ...(grades.na_as_ff ? [{ letter: 'NA', coefficient: 0, min: 0, max: 0 }] : [])],
    [grades],
  )
  const coefficients = useMemo(() => Object.fromEntries(options.map((o) => [o.letter, o.coefficient])), [options])
  const result = computeGpa(rows, coefficients, previousGpa, previousCredits)
  const targetValue = parseNumber(target)
  const needed = targetValue !== null ? requiredTermAverage(result, targetValue) : null
  const shown = result.cumulative ?? result.termAverage
  const honors = rules.honors
  const minGpa = rules.graduation?.min_gpa ?? null

  const update = (id: number, patch: Partial<CourseRow>) =>
    setRows((list) => list.map((row) => (row.id === id ? { ...row, ...patch } : row)))

  // Onur dereceleri genel ortalamaya göre verilir; yalnızca dönem ortalaması biliniyorsa onun üzerinden gösterilir
  const basis = result.cumulative !== null ? 'Genel ortalamanız' : 'Bu dönemin ortalaması'
  let standing: string | null = null
  if (shown !== null && honors?.high_honor && shown >= honors.high_honor[0]) {
    standing = `${basis} yüksek onur aralığında (${formatTr(honors.high_honor[0])}–${formatTr(honors.high_honor[1])})`
  } else if (shown !== null && honors?.honor && shown >= honors.honor[0]) {
    standing = `${basis} onur aralığında (${formatTr(honors.honor[0])}–${formatTr(honors.honor[1])})`
  }
  const belowGraduation = result.cumulative !== null && minGpa !== null && result.cumulative < minGpa

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
      <div className={clsx(panelClass, 'flex flex-col gap-4')}>
        <div>
          <h2 className="text-sm font-bold text-slate-800 dark:text-slate-100">Bu dönemin dersleri</h2>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
            Her ders için AKTS ve harf notunu girin. Tekrar ettiğiniz bir dersin eski notunu da seçerseniz genel
            ortalamada en son not geçerli olur.
          </p>
        </div>

        <div className="flex flex-col gap-2">
          <div className="hidden grid-cols-[minmax(0,1fr)_4.5rem_7rem_7.5rem_2rem] gap-2 px-0.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500 sm:grid dark:text-slate-400">
            <span>Ders (isteğe bağlı)</span>
            <span>AKTS</span>
            <span>Harf notu</span>
            <span>Tekrarsa eski not</span>
            <span />
          </div>
          {rows.map((row, i) => (
            <div
              key={row.id}
              className="grid grid-cols-[3.5rem_minmax(0,1fr)_minmax(0,1fr)_1.5rem] gap-1.5 rounded-xl border border-slate-100 p-2 sm:grid-cols-[minmax(0,1fr)_4.5rem_7rem_7.5rem_2rem] sm:gap-2 sm:border-0 sm:p-0 dark:border-arel-800"
            >
              <input
                value={row.name}
                onChange={(e) => update(row.id, { name: e.target.value })}
                placeholder={`Ders ${i + 1}`}
                className={clsx(inputClass, 'col-span-4 sm:col-span-1')}
                aria-label={`Ders ${i + 1} adı`}
              />
              <input
                value={row.akts}
                onChange={(e) => update(row.id, { akts: e.target.value })}
                inputMode="decimal"
                placeholder="AKTS"
                className={inputClass}
                aria-label={`Ders ${i + 1} AKTS`}
              />
              <GradeSelect
                value={row.grade}
                onChange={(grade) => update(row.id, { grade })}
                options={options}
                placeholder="Not"
                label={`Ders ${i + 1} harf notu`}
              />
              <GradeSelect
                value={row.previous}
                onChange={(previous) => update(row.id, { previous })}
                options={options}
                placeholder="İlk kez"
                label={`Ders ${i + 1} tekrar ediliyorsa eski notu`}
              />
              <button
                type="button"
                onClick={() => setRows((list) => (list.length > 1 ? list.filter((r) => r.id !== row.id) : [emptyRow()]))}
                className="inline-flex items-center justify-center rounded-lg text-slate-500 transition hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-900/30"
                aria-label={`Ders ${i + 1}'i sil`}
                title="Dersi sil"
              >
                <X size={16} />
              </button>
            </div>
          ))}
          <button
            type="button"
            onClick={() => setRows((list) => [...list, emptyRow()])}
            className="inline-flex w-fit items-center gap-1.5 rounded-lg border border-dashed border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-600 transition hover:border-gold-500 hover:text-arel-700 dark:border-arel-700 dark:text-slate-300 dark:hover:text-gold-200"
          >
            <Plus size={14} /> Ders ekle
          </button>
        </div>

        <div className="border-t border-slate-100 pt-3 dark:border-arel-800">
          <h2 className="text-sm font-bold text-slate-800 dark:text-slate-100">Önceki dönemler (isteğe bağlı)</h2>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
            Transkriptinizdeki genel ortalamayı ve tamamladığınız AKTS'yi girerseniz yeni genel ortalamanız hesaplanır.
          </p>
          <div className="mt-2 grid grid-cols-2 gap-3 sm:max-w-md">
            <Field label="Genel ortalama (GNO)">
              <input value={previousGpa} onChange={(e) => setPreviousGpa(e.target.value)} inputMode="decimal" placeholder="ör. 2,85" className={inputClass} />
            </Field>
            <Field label="Tamamlanan AKTS">
              <input value={previousCredits} onChange={(e) => setPreviousCredits(e.target.value)} inputMode="decimal" placeholder="ör. 90" className={inputClass} />
            </Field>
          </div>
        </div>
      </div>

      <div className="flex flex-col gap-4">
        <section className={panelClass} aria-live="polite" aria-label="Sonuç">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">Dönem ortalaması</p>
              <p className="mt-1 text-3xl font-bold tracking-tight text-arel-800 dark:text-white" style={{ fontVariantNumeric: 'tabular-nums' }}>
                {result.termAverage !== null ? formatTr(result.termAverage) : '–'}
              </p>
              <p className="text-[11.5px] text-slate-500 dark:text-slate-400">{result.termCredits ? `${formatTr(result.termCredits, 0)} AKTS` : 'YNO'}</p>
            </div>
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">Genel ortalama</p>
              <p className="mt-1 text-3xl font-bold tracking-tight text-arel-800 dark:text-white" style={{ fontVariantNumeric: 'tabular-nums' }}>
                {result.cumulative !== null ? formatTr(result.cumulative) : '–'}
              </p>
              <p className="text-[11.5px] text-slate-500 dark:text-slate-400">
                {result.totalCredits ? `${formatTr(result.totalCredits, 0)} AKTS` : 'GNO · önceki dönemleri girin'}
              </p>
            </div>
          </div>

          <div className="mt-3 flex flex-col gap-1.5 text-[12.5px]">
            {standing && (
              <p className="flex items-start gap-1.5 text-gold-700 dark:text-gold-200">
                <Award size={15} className="mt-px shrink-0" />
                <span>
                  {standing}. NA/FF notunuz ve disiplin cezanız yoksa geçerlidir.{' '}
                  <RuleSource source={honors?.source} onOpen={onOpenSource} />
                </span>
              </p>
            )}
            {result.cumulative !== null && minGpa !== null && (
              <p className={clsx('flex items-start gap-1.5', belowGraduation ? 'text-rose-700 dark:text-rose-300' : 'text-emerald-700 dark:text-emerald-300')}>
                {belowGraduation ? <CircleAlert size={15} className="mt-px shrink-0" /> : <CircleCheck size={15} className="mt-px shrink-0" />}
                <span>
                  {belowGraduation
                    ? `Mezuniyet için genel ortalama en az ${formatTr(minGpa)} olmalı.`
                    : `Mezuniyet için gereken ${formatTr(minGpa)} sınırının üstünde.`}{' '}
                  <RuleSource source={rules.graduation?.source} onOpen={onOpenSource} />
                </span>
              </p>
            )}
            {result.hasNA && grades.na_as_ff && (
              <p className="flex items-start gap-1.5 text-slate-600 dark:text-slate-300">
                <CircleAlert size={15} className="mt-px shrink-0" />
                <span>
                  NA (devamsız) notu ortalamaya FF gibi 0,00 olarak girer.{' '}
                  <RuleSource source={grades.source} onOpen={onOpenSource} />
                </span>
              </p>
            )}
          </div>
        </section>

        <section className={panelClass}>
          <h2 className="flex items-center gap-1.5 text-sm font-bold text-slate-800 dark:text-slate-100">
            <Target size={15} className="text-gold-600 dark:text-gold-400" /> Hedef ortalama
          </h2>
          <div className="mt-2 flex items-center gap-2">
            <input
              value={target}
              onChange={(e) => setTarget(e.target.value)}
              inputMode="decimal"
              placeholder="ör. 3,00"
              className={clsx(inputClass, 'w-24')}
              aria-label="Hedef genel ortalama"
            />
            <span className="text-xs text-slate-500 dark:text-slate-400">genel ortalamaya ulaşmak için</span>
          </div>
          <p className="mt-2 text-[12.5px] text-slate-600 dark:text-slate-300">
            {targetValue === null
              ? 'Bir hedef yazın; bu dönem kaç ortalama yapmanız gerektiğini hesaplayayım.'
              : needed === null
                ? 'Önceki genel ortalamanızı, tamamlanan AKTS’yi ve bu dönemin derslerinin AKTS’sini girin.'
                : needed > 4
                  ? 'Bu dönemin AKTS’siyle bu hedefe ulaşılamıyor (4,00’ün üstünde ortalama gerekir).'
                  : needed <= 0
                    ? 'Bu dönemin notlarından bağımsız olarak hedefin üstündesiniz.'
                    : <>Bu dönem en az <b className="text-arel-800 dark:text-white">{formatTr(Math.ceil(needed * 100 - 1e-9) / 100)}</b> ortalama yapmalısınız.</>}
          </p>
        </section>

        <details className={clsx(panelClass, 'group')}>
          <summary className="cursor-pointer text-sm font-bold text-slate-800 marker:text-gold-500 dark:text-slate-100">
            Harf notları ve katsayılar
          </summary>
          <table className="mt-2 w-full text-left text-[12.5px]">
            <thead className="text-[11px] uppercase tracking-wide text-slate-500 dark:text-slate-400">
              <tr>
                <th className="py-1">Harf</th>
                <th className="py-1 text-right">Katsayı</th>
                <th className="py-1 text-right">Puan</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-arel-800" style={{ fontVariantNumeric: 'tabular-nums' }}>
              {grades.rows.map((g) => (
                <tr key={g.letter}>
                  <td className="py-1 font-semibold text-slate-700 dark:text-slate-200">{g.letter}</td>
                  <td className="py-1 text-right">{formatTr(g.coefficient)}</td>
                  <td className="py-1 text-right text-slate-500 dark:text-slate-400">{g.min}–{g.max}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11.5px] text-slate-500 dark:text-slate-400">
            {grades.extracted ? 'Kaynak:' : 'Yönetmelik maddesi okunamadı; yaygın değerler kullanılıyor.'}
            <RuleSource source={grades.source} onOpen={onOpenSource} label={grades.source ? `Harf notları · Madde ${grades.source.article_no}` : undefined} />
            <RuleSource source={rules.average?.source} onOpen={onOpenSource} label={rules.average?.source ? `Ortalama hesabı · Madde ${rules.average.source.article_no}` : undefined} />
          </div>
        </details>
      </div>
    </div>
  )
}
