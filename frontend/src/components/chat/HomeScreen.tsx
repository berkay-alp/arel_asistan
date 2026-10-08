import { useEffect, useState } from 'react'
import { ArrowUpRight, BookOpenCheck, Calculator, CalendarCheck, CalendarClock, ExternalLink, FileClock, Library, Megaphone } from 'lucide-react'
import { Link } from 'react-router-dom'
import clsx from 'clsx'
import { api } from '../../api/client'
import type { CalendarEvent, HomeData, Program } from '../../api/types'
import { ChangeSummaryCard } from '../ChangeSummary'
import { Logo } from '../Logo'
import { ProgramChips } from './ProgramSelect'

const EXAMPLE_QUESTIONS = [
  'Devamsızlık sınırı nedir?',
  'Bütünleme sınavına kimler girebilir?',
  'Çift anadala başvuru şartları neler?',
  'Yaz okulunda en fazla kaç ders alabilirim?',
]

const MONTHS = ['Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara']

function eventWhen(event: CalendarEvent): string {
  if (event.ongoing) {
    return event.days_to_end === 0 ? 'Sürüyor · bugün son gün' : `Sürüyor · son güne ${event.days_to_end} gün`
  }
  return event.days_left === 0 ? 'Bugün' : event.days_left === 1 ? 'Yarın' : `${event.days_left} gün sonra`
}

function DateBadge({ event }: { event: CalendarEvent }) {
  const date = new Date(`${event.ongoing ? event.end : event.start}T00:00:00`)
  return (
    <div
      className={clsx(
        'flex w-11 shrink-0 flex-col items-center rounded-lg border py-1 leading-none',
        event.ongoing
          ? 'border-gold-300 bg-gold-50 text-gold-700 dark:border-gold-600/60 dark:bg-gold-700/20 dark:text-gold-200'
          : 'border-arel-100 bg-arel-50 text-arel-700 dark:border-arel-700 dark:bg-arel-800/60 dark:text-slate-200',
      )}
    >
      <span className="text-base font-bold">{date.getDate()}</span>
      <span className="text-[10px] font-semibold uppercase">{MONTHS[date.getMonth()]}</span>
    </div>
  )
}

const card = 'rounded-2xl border border-slate-200 bg-white p-4 text-left shadow-sm dark:border-arel-800 dark:bg-arel-900/60'

interface Props {
  program: Program | null
  onProgramChange: (program: Program | null) => void
  onAsk: (question: string) => void
}

/** Boş sohbet ekranı: karşılama, program seçimi, örnek sorular, yaklaşan tarihler ve son duyurular. */
export function HomeScreen({ program, onProgramChange, onAsk }: Props) {
  const [home, setHome] = useState<HomeData | null>(null)

  useEffect(() => {
    let cancelled = false
    api
      .home(program)
      .then((data) => !cancelled && setHome(data))
      .catch(() => !cancelled && setHome(null))
    return () => {
      cancelled = true
    }
  }, [program])

  const events = home?.upcoming.events ?? []
  const announcements = home?.announcements ?? []
  const changes = home?.changes ?? []

  return (
    <div className="fade-in mx-auto flex max-w-3xl flex-col items-center px-2 pt-4 text-center sm:pt-8">
      <Logo size={76} />
      <h1 className="mt-3 text-2xl font-bold tracking-tight text-arel-800 sm:text-3xl dark:text-white">
        Merhaba! Ben <span className="text-gold-600 dark:text-gold-400">AREL Asistan</span>
      </h1>
      <p className="mt-2 max-w-xl text-[15px] text-slate-600 dark:text-slate-300">
        İstanbul Arel Üniversitesi yönetmelik, yönerge, akademik takvim ve duyurularına dayanarak sorularını
        <strong className="font-semibold text-arel-700 dark:text-gold-300"> kaynak göstererek</strong> cevaplıyorum.
      </p>

      <div className="mt-5">
        <ProgramChips program={program} onChange={onProgramChange} />
      </div>

      <div className="mt-6 grid w-full gap-2.5 sm:grid-cols-2">
        {EXAMPLE_QUESTIONS.map((question) => (
          <button
            key={question}
            type="button"
            onClick={() => onAsk(question)}
            className="group flex items-center gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 text-left text-sm font-medium text-slate-700 shadow-sm transition hover:-translate-y-0.5 hover:border-gold-400 hover:shadow-md dark:border-arel-800 dark:bg-arel-900/60 dark:text-slate-200 dark:hover:border-gold-500/60"
          >
            <BookOpenCheck size={18} className="shrink-0 text-arel-500 dark:text-gold-400" />
            <span className="flex-1">{question}</span>
            <ArrowUpRight size={16} className="shrink-0 text-slate-300 transition group-hover:text-gold-500" />
          </button>
        ))}
      </div>

      <div className="mt-3 flex flex-wrap justify-center gap-2">
        {[
          { to: '/kutuphane', label: 'Yönetmelikleri incele', icon: Library },
          { to: '/araclar', label: 'Not ortalamamı hesapla', icon: Calculator },
          { to: '/araclar?arac=devamsizlik', label: 'Devamsızlık hakkımı hesapla', icon: CalendarCheck },
        ].map(({ to, label, icon: Icon }) => (
          <Link
            key={to}
            to={to}
            className="inline-flex items-center gap-1.5 rounded-full border border-arel-200 bg-arel-50 px-3.5 py-1.5 text-[13px] font-semibold text-arel-700 transition hover:border-gold-400 dark:border-arel-700 dark:bg-arel-800/50 dark:text-gold-200"
          >
            <Icon size={15} /> {label}
          </Link>
        ))}
      </div>

      {changes.length > 0 && (
        <section className={clsx(card, 'mt-6 w-full')} aria-labelledby="son-degisiklikler">
          <h2 id="son-degisiklikler" className="mb-1.5 flex items-center gap-2 text-sm font-bold text-arel-800 dark:text-white">
            <FileClock size={16} className="text-gold-600 dark:text-gold-400" /> Yönetmeliklerdeki son değişiklikler
          </h2>
          <div className="flex flex-col gap-1">
            {changes.map((item) => (
              <ChangeSummaryCard key={item.id} item={item} />
            ))}
          </div>
        </section>
      )}

      {(events.length > 0 || announcements.length > 0) && (
        <div className={clsx('grid w-full gap-3 pb-4 md:grid-cols-2', changes.length > 0 ? 'mt-3' : 'mt-6')}>
          {events.length > 0 && (
            <section className={card} aria-labelledby="yaklasan-tarihler">
              <h2 id="yaklasan-tarihler" className="mb-2.5 flex items-center gap-2 text-sm font-bold text-arel-800 dark:text-white">
                <CalendarClock size={16} className="text-gold-600 dark:text-gold-400" /> Yaklaşan tarihler
              </h2>
              <ul className="flex flex-col gap-1">
                {events.map((event) => (
                  <li key={`${event.title}-${event.start}`}>
                    <button
                      type="button"
                      onClick={() => onAsk(`${event.title} ne zaman?`)}
                      className="flex w-full items-center gap-3 rounded-xl p-1.5 text-left transition hover:bg-slate-50 dark:hover:bg-arel-800/50"
                      title="Asistana sor"
                    >
                      <DateBadge event={event} />
                      <span className="min-w-0">
                        <span className="line-clamp-2 text-[13px] font-medium leading-snug text-slate-700 dark:text-slate-200">
                          {event.title}
                        </span>
                        <span className="text-[11.5px] text-slate-500 dark:text-slate-400">
                          {event.label} · {eventWhen(event)}
                        </span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
              {home?.upcoming.calendar && (
                <a
                  href={home.upcoming.url ?? undefined}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-2 inline-flex items-center gap-1 text-[11.5px] text-slate-400 hover:text-arel-600 dark:hover:text-gold-300"
                >
                  Kaynak: {home.upcoming.calendar} <ExternalLink size={11} />
                </a>
              )}
            </section>
          )}
          {announcements.length > 0 && (
            <section className={card} aria-labelledby="son-duyurular">
              <h2 id="son-duyurular" className="mb-2.5 flex items-center gap-2 text-sm font-bold text-arel-800 dark:text-white">
                <Megaphone size={16} className="text-gold-600 dark:text-gold-400" /> Son duyurular
              </h2>
              <ul className="flex flex-col gap-1">
                {announcements.map((item) => (
                  <li key={item.id}>
                    <a
                      href={item.url}
                      target="_blank"
                      rel="noreferrer"
                      className="group flex items-start gap-2 rounded-xl p-1.5 transition hover:bg-slate-50 dark:hover:bg-arel-800/50"
                    >
                      <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-gold-500" aria-hidden="true" />
                      <span className="min-w-0 flex-1">
                        <span className="line-clamp-2 text-[13px] font-medium leading-snug text-slate-700 group-hover:text-arel-700 dark:text-slate-200 dark:group-hover:text-gold-200">
                          {item.title}
                        </span>
                        {item.date && <span className="text-[11.5px] text-slate-500 dark:text-slate-400">{item.date}</span>}
                      </span>
                      <ExternalLink size={12} className="mt-1 shrink-0 text-slate-300 group-hover:text-arel-500" />
                    </a>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}
    </div>
  )
}
