import { useCallback, useEffect, useState } from 'react'
import { Calculator, CalendarCheck, ExternalLink, Info } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import clsx from 'clsx'
import { api } from '../api/client'
import type { Source, ToolRules } from '../api/types'
import { ProgramChips } from '../components/chat/ProgramSelect'
import { SourcePanel } from '../components/chat/SourcePanel'
import { AttendanceCalculator } from '../components/tools/AttendanceCalculator'
import { GpaCalculator } from '../components/tools/GpaCalculator'
import { useProgram } from '../hooks/useProgram'

const TABS = [
  { id: 'ortalama', label: 'Not ortalaması', icon: Calculator },
  { id: 'devamsizlik', label: 'Devamsızlık', icon: CalendarCheck },
] as const

type TabId = (typeof TABS)[number]['id']

/** Öğrenci araçları: not ortalaması ve devamsızlık hesaplayıcıları. Kurallar programın yönetmeliğinden okunur. */
export function ToolsPage() {
  const { program, setProgram } = useProgram()
  const [params, setParams] = useSearchParams()
  const tab: TabId = params.get('arac') === 'devamsizlik' ? 'devamsizlik' : 'ortalama'
  const [rules, setRules] = useState<ToolRules | null>(null)
  const [failedFor, setFailedFor] = useState<string | null>(null)
  const [openSource, setOpenSource] = useState<Source | null>(null)
  const closePanel = useCallback(() => setOpenSource(null), [])
  const key = program ?? 'onlisans_lisans'

  useEffect(() => {
    let cancelled = false
    api
      .toolRules(program)
      .then((data) => !cancelled && setRules(data))
      .catch(() => !cancelled && setFailedFor(program ?? 'onlisans_lisans'))
    return () => {
      cancelled = true
    }
  }, [program])

  const current = rules && rules.program === key ? rules : null
  const failed = !current && failedFor === key

  return (
    <main className="mx-auto w-full max-w-6xl px-3 py-5 sm:px-6">
      <div className="fade-in flex flex-col items-center text-center">
        <h1 className="text-2xl font-bold tracking-tight text-arel-800 dark:text-white">Öğrenci araçları</h1>
        <p className="mt-1.5 max-w-2xl text-[14.5px] text-slate-600 dark:text-slate-300">
          Katsayılar ve sınırlar seçtiğiniz programın yönetmeliğinden okunur; her sonucun yanında dayandığı madde var.
        </p>
        <div className="mt-4">
          <ProgramChips program={program} onChange={setProgram} />
        </div>
        {current?.regulation && (
          <a
            href={current.regulation.url}
            target="_blank"
            rel="noreferrer"
            className="mt-2 inline-flex items-center gap-1 text-[11.5px] text-slate-500 hover:text-arel-700 dark:text-slate-400 dark:hover:text-gold-300"
          >
            Kurallar: {current.regulation.short_title} <ExternalLink size={11} />
          </a>
        )}
      </div>

      <div className="mt-5 flex justify-center" role="tablist" aria-label="Hesaplayıcılar">
        <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1 shadow-sm dark:border-arel-800 dark:bg-arel-900/60">
          {TABS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={tab === id}
              onClick={() => setParams(id === 'ortalama' ? {} : { arac: id }, { replace: true })}
              className={clsx(
                'inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-sm font-semibold transition',
                tab === id
                  ? 'bg-arel-700 text-white dark:bg-gold-500 dark:text-arel-950'
                  : 'text-slate-600 hover:text-arel-700 dark:text-slate-300 dark:hover:text-gold-200',
              )}
            >
              <Icon size={15} /> {label}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-5" role="tabpanel">
        {failed && (
          <p className="rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:bg-rose-900/30 dark:text-rose-200">
            Kurallar yüklenemedi. Uygulamanın çalıştığından emin olup sayfayı yenileyin.
          </p>
        )}
        {!current && !failed && <p className="text-center text-sm text-slate-500">Yükleniyor…</p>}
        {current && tab === 'ortalama' &&
          (current.grades ? (
            <GpaCalculator key={current.program} grades={current.grades} rules={current} onOpenSource={setOpenSource} />
          ) : (
            <p className="mx-auto flex max-w-xl items-start gap-2 rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-600 dark:border-arel-800 dark:bg-arel-900/60 dark:text-slate-300">
              <Info size={16} className="mt-0.5 shrink-0 text-gold-600" />
              Hazırlık programında harf notu ortalaması hesaplanmaz; başarı modül sınavlarıyla belirlenir. Devamsızlık
              hesaplayıcıyı kullanabilir veya asistana sorabilirsiniz.
            </p>
          ))}
        {current && tab === 'devamsizlik' && (
          <AttendanceCalculator key={current.program} rules={current} onOpenSource={setOpenSource} />
        )}
      </div>

      <SourcePanel source={openSource} onClose={closePanel} hideScore />
    </main>
  )
}
