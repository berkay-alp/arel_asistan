import { ArrowUpRight, BookOpenCheck } from 'lucide-react'
import { Logo } from '../Logo'

export const EXAMPLE_QUESTIONS = [
  'Devamsızlık sınırı nedir?',
  'Bütünleme sınavına kimler girebilir?',
  'Çift anadala başvuru şartları neler?',
  'Yaz okulunda en fazla kaç ders alabilirim?',
  'Erasmus başvurusu için not ortalaması kaç olmalı?',
  'Yatay geçiş nasıl yapılır?',
]

/** Boş sohbet ekranı: karşılama + örnek soru butonları. */
export function ExampleQuestions({ onPick }: { onPick: (question: string) => void }) {
  return (
    <div className="fade-in mx-auto flex max-w-3xl flex-col items-center px-2 pt-6 text-center sm:pt-12">
      <Logo size={64} />
      <h1 className="mt-4 text-2xl font-bold tracking-tight text-arel-800 sm:text-3xl dark:text-white">
        Merhaba! Ben <span className="text-gold-600 dark:text-gold-400">AREL Asistan</span>
      </h1>
      <p className="mt-2 max-w-xl text-[15px] text-slate-600 dark:text-slate-300">
        İstanbul Arel Üniversitesi yönetmelik, yönerge, akademik takvim ve duyurularına dayanarak sorularını
        <strong className="font-semibold text-arel-700 dark:text-gold-300"> kaynak göstererek</strong> cevaplıyorum.
      </p>
      <div className="mt-8 grid w-full gap-2.5 sm:grid-cols-2">
        {EXAMPLE_QUESTIONS.map((question) => (
          <button
            key={question}
            type="button"
            onClick={() => onPick(question)}
            className="group flex items-center gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 text-left text-sm font-medium text-slate-700 shadow-sm transition hover:-translate-y-0.5 hover:border-gold-400 hover:shadow-md dark:border-arel-800 dark:bg-arel-900/60 dark:text-slate-200 dark:hover:border-gold-500/60"
          >
            <BookOpenCheck size={18} className="shrink-0 text-arel-500 dark:text-gold-400" />
            <span className="flex-1">{question}</span>
            <ArrowUpRight size={16} className="shrink-0 text-slate-300 transition group-hover:text-gold-500" />
          </button>
        ))}
      </div>
    </div>
  )
}
