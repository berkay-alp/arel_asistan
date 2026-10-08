import { useState } from 'react'
import { CircleAlert, CircleCheck, TriangleAlert } from 'lucide-react'
import clsx from 'clsx'
import type { Source, ToolRules } from '../../api/types'
import { computeAttendance, parseNumber, type AttendanceResult } from '../../lib/calculators'
import { Field, RuleQuote, RuleSource, inputClass, panelClass } from './ui'

interface Props {
  rules: ToolRules
  onOpenSource: (source: Source) => void
}

const STATUS = {
  ok: { label: 'Güvende', icon: CircleCheck, text: 'text-emerald-700 dark:text-emerald-300', bar: 'bg-emerald-500' },
  warning: { label: 'Sınıra yakın', icon: TriangleAlert, text: 'text-amber-700 dark:text-amber-300', bar: 'bg-amber-500' },
  over: { label: 'Sınır aşıldı', icon: CircleAlert, text: 'text-rose-700 dark:text-rose-300', bar: 'bg-rose-500' },
}

function ResultCard({ title, minPct, weeklyHours, result }: {
  title: string
  minPct: number
  weeklyHours: number
  result: AttendanceResult
}) {
  const status = STATUS[result.status]
  const Icon = status.icon
  const used = result.allowedAbsence > 0 ? Math.min(result.used / result.allowedAbsence, 1) : result.used > 0 ? 1 : 0
  return (
    <section className={panelClass} aria-label={`${title} sonucu`}>
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-bold text-slate-800 dark:text-slate-100">{title}</h3>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Dönem boyunca {result.totalHours} saat · en az %{minPct} devam ({result.minAttendHours} saat)
          </p>
        </div>
        <span className={clsx('inline-flex shrink-0 items-center gap-1 text-xs font-semibold', status.text)}>
          <Icon size={14} /> {status.label}
        </span>
      </div>
      <div className="mt-3 grid grid-cols-3 gap-2 text-center" style={{ fontVariantNumeric: 'tabular-nums' }}>
        {[
          ['Hakkınız', result.allowedAbsence],
          ['Kullanılan', result.used],
          ['Kalan', Math.max(result.remaining, 0)],
        ].map(([label, value]) => (
          <div key={label} className="rounded-xl bg-slate-50 py-2 dark:bg-arel-950/40">
            <p className="text-2xl font-bold text-arel-800 dark:text-white">{value}</p>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">{label} (saat)</p>
          </div>
        ))}
      </div>
      <div className="mt-3 h-2 overflow-hidden rounded-full bg-slate-100 dark:bg-arel-800" role="img"
        aria-label={`Devamsızlık hakkının yüzde ${Math.round(used * 100)}'i kullanıldı`}>
        <div className={clsx('h-full rounded-full transition-all', status.bar)} style={{ width: `${used * 100}%` }} />
      </div>
      <p className={clsx('mt-2 text-[12.5px]', result.status === 'over' ? status.text : 'text-slate-600 dark:text-slate-300')}>
        {result.status === 'over'
          ? `Sınırı ${-result.remaining} saat aştınız: bu dersin dönem sonu sınavına giremeyebilirsiniz.`
          : weeklyHours > 0 && result.remainingWeeks > 0
            ? `Kalan hakkınız yaklaşık ${result.remainingWeeks} haftalık derse denk geliyor.`
            : result.remaining === 0
              ? 'Hakkınızın tamamını kullandınız; bundan sonraki her saat sınırı aşar.'
              : `Kalan hakkınız bir haftalık dersten az (${result.remaining} saat).`}
      </p>
    </section>
  )
}

/** Devamsızlık hesaplayıcı: devam şartı ve yarıyıl süresi programın yönetmeliğinden okunur. */
export function AttendanceCalculator({ rules, onOpenSource }: Props) {
  const { theory_min_pct: theoryPct, practice_min_pct: practicePct, source } = rules.attendance
  const [theoryHours, setTheoryHours] = useState('3')
  const [practiceHours, setPracticeHours] = useState('0')
  const [weeks, setWeeks] = useState(String(rules.semester_weeks.weeks))
  const [absentTheory, setAbsentTheory] = useState('0')
  const [absentPractice, setAbsentPractice] = useState('0')

  const weekCount = Math.max(parseNumber(weeks) ?? 0, 0)
  const tHours = Math.max(parseNumber(theoryHours) ?? 0, 0)
  const pHours = Math.max(parseNumber(practiceHours) ?? 0, 0)
  const theory = computeAttendance(tHours, weekCount, theoryPct, Math.max(parseNumber(absentTheory) ?? 0, 0))
  const practice = computeAttendance(pHours, weekCount, practicePct, Math.max(parseNumber(absentPractice) ?? 0, 0))
  const samePct = theoryPct === practicePct

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
      <div className={clsx(panelClass, 'flex flex-col gap-4')}>
        <div>
          <h2 className="text-sm font-bold text-slate-800 dark:text-slate-100">Dersin bilgileri</h2>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
            Ders programınızdaki haftalık saatleri ve şimdiye kadar gelmediğiniz saatleri girin.
          </p>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Field label={samePct ? 'Haftalık ders saati' : 'Haftalık teorik saat'}>
            <input value={theoryHours} onChange={(e) => setTheoryHours(e.target.value)} inputMode="decimal" className={inputClass} />
          </Field>
          <Field label="Gelmediğim saat">
            <input value={absentTheory} onChange={(e) => setAbsentTheory(e.target.value)} inputMode="decimal" className={inputClass} />
          </Field>
          {!samePct && (
            <>
              <Field label="Haftalık uygulama/lab saati" hint="Uygulaması yoksa 0 bırakın">
                <input value={practiceHours} onChange={(e) => setPracticeHours(e.target.value)} inputMode="decimal" className={inputClass} />
              </Field>
              <Field label="Gelmediğim uygulama saati">
                <input value={absentPractice} onChange={(e) => setAbsentPractice(e.target.value)} inputMode="decimal" className={inputClass} />
              </Field>
            </>
          )}
          <Field
            label="Yarıyıl süresi (hafta)"
            hint={
              <span className="inline-flex flex-wrap items-center gap-1">
                {rules.semester_weeks.extracted ? 'Yönetmelikten:' : 'Varsayılan; ders programınıza göre değiştirin.'}
                <RuleSource source={rules.semester_weeks.source} onOpen={onOpenSource} />
              </span>
            }
          >
            <input value={weeks} onChange={(e) => setWeeks(e.target.value)} inputMode="numeric" className={inputClass} />
          </Field>
        </div>
        <RuleQuote source={source} onOpen={onOpenSource}>
          <p className="font-semibold text-slate-700 dark:text-slate-200">
            {samePct
              ? `Derslerin en az %${theoryPct}'ine devam zorunlu.`
              : `Teorik derslere en az %${theoryPct}, uygulama ve laboratuvarlara en az %${practicePct} devam zorunlu.`}
          </p>
          {!rules.attendance.extracted && (
            <p className="mt-1 text-slate-500">Yönetmelik maddesi okunamadı; yaygın oranlar kullanılıyor.</p>
          )}
        </RuleQuote>
      </div>

      <div className="flex flex-col gap-4">
        {tHours > 0 && weekCount > 0 && (
          <ResultCard title={samePct ? 'Devamsızlık hakkı' : 'Teorik ders'} minPct={theoryPct} weeklyHours={tHours} result={theory} />
        )}
        {!samePct && pHours > 0 && weekCount > 0 && (
          <ResultCard title="Uygulama / laboratuvar" minPct={practicePct} weeklyHours={pHours} result={practice} />
        )}
        {(tHours <= 0 || weekCount <= 0) && (
          <p className={clsx(panelClass, 'text-sm text-slate-500')}>Haftalık ders saatini ve yarıyıl süresini girin.</p>
        )}
        <p className="px-1 text-[11.5px] leading-relaxed text-slate-500 dark:text-slate-400">
          Sağlık raporu veya temsil faaliyetleri gibi istisnalar programdan programa değişir; maddenin tamamını okuyun.
          Kesin durumunuzu öğretim elemanınızdan veya ÖBS'den kontrol edin.
        </p>
      </div>
    </div>
  )
}
