import { useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  Calculator,
  Check,
  Copy,
  CornerDownRight,
  Printer,
  Search,
  ShieldCheck,
  Sparkles,
  UserRound,
  Volume2,
  VolumeX,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import clsx from 'clsx'
import type { Source } from '../../api/types'
import type { UiMessage } from '../../hooks/useChat'
import { numberCitations, plainTextWithSources } from '../../lib/citations'
import { printAnswer } from '../../lib/print'
import { canSpeak, speak, stopSpeaking, toSpeechText } from '../../lib/speech'
import { Markdown } from '../Markdown'
import { Logo } from '../Logo'
import { FeedbackButtons } from './FeedbackButtons'
import { SourceList } from './SourceList'

interface Props {
  message: UiMessage
  /** Bu cevabın sorusu (kopyalama/yazdırma için). */
  question?: string
  sessionId: string | null
  /** Takip sorusu önerileri yalnızca son cevapta gösterilir. */
  isLast: boolean
  busy: boolean
  onOpenSource: (source: Source) => void
  onAsk: (question: string) => void
  /** Paylaşılan sohbet: geri bildirim, öneriler ve hesaplayıcı bağlantısı gösterilmez. */
  readOnly?: boolean
}

const PROVIDER_LABELS: Record<string, string> = {
  extractive: 'alıntı modu',
  esik: 'belgelerde yok',
  sohbet: 'sohbet',
  koruma: 'güvenlik filtresi',
}

function providerLabel(provider: string): string {
  return PROVIDER_LABELS[provider] ?? provider.replace(/^gemini:/, '')
}

// Ortalama veya devamsızlık sorularının altında ilgili hesaplayıcıya bağlantı
const TOOL_LINKS = [
  { pattern: /devams[ıi]z|devam (zorunlu|şart|sart|oran|sınır|sinir)|attendance|absence/i, to: '/araclar?arac=devamsizlik', label: 'Devamsızlık hesaplayıcıyı aç' },
  { pattern: /ortalama|\b(gno|agno|gano|yno|ysno|gpa)\b|harf not|katsay|onur öğrenci|average/i, to: '/araclar', label: 'Not ortalaması hesaplayıcıyı aç' },
]

const iconButton =
  'inline-flex h-7 items-center gap-1 rounded-lg px-2 text-[11.5px] font-medium text-slate-500 transition hover:bg-slate-100 hover:text-arel-700 dark:text-slate-400 dark:hover:bg-arel-800 dark:hover:text-gold-200'

export function MessageBubble({ message, question, sessionId, isLast, busy, onOpenSource, onAsk, readOnly = false }: Props) {
  const answerRef = useRef<HTMLDivElement>(null)
  const [copied, setCopied] = useState(false)
  const [speaking, setSpeaking] = useState(false)
  const numbered = useMemo(
    () => numberCitations(message.content, message.sources),
    [message.content, message.sources],
  )

  if (message.role === 'user') {
    return (
      <div className="fade-in flex justify-end gap-2">
        <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-tr-md bg-arel-700 px-4 py-2.5 text-[15px] text-white shadow-sm dark:bg-arel-600">
          {message.content}
        </div>
        <div className="mt-0.5 hidden h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gold-100 text-gold-700 sm:flex dark:bg-gold-700/30 dark:text-gold-200">
          <UserRound size={16} />
        </div>
      </div>
    )
  }

  const streaming = message.status === 'streaming'
  const meta = message.meta
  const tool = question ? TOOL_LINKS.find((t) => t.pattern.test(question)) : undefined
  const rewritten = meta && meta.rewrite_method.startsWith('llm_condense') && meta.standalone_query
  const provider = message.done?.provider
  const openByIndex = (index: number) => {
    const source = message.sources?.find((s) => s.index === index)
    if (source) onOpenSource(source)
  }

  const copy = async () => {
    const text = plainTextWithSources(numbered.markdown, numbered.groups)
    try {
      await navigator.clipboard.writeText(question ? `Soru: ${question}\n\n${text}` : text)
    } catch {
      const area = document.createElement('textarea')
      area.value = text
      document.body.appendChild(area)
      area.select()
      document.execCommand('copy')
      area.remove()
    }
    setCopied(true)
    setTimeout(() => setCopied(false), 1800)
  }

  const toggleSpeech = () => {
    if (speaking) {
      stopSpeaking()
      setSpeaking(false)
      return
    }
    setSpeaking(true)
    speak(toSpeechText(numbered.markdown), meta?.language === 'en' ? 'en' : 'tr', () => setSpeaking(false))
  }

  return (
    <div className="fade-in flex gap-2">
      <div className="mt-0.5 hidden shrink-0 sm:block">
        <Logo size={32} />
      </div>
      <div className="min-w-0 flex-1">
        <div className="rounded-2xl rounded-tl-md border border-slate-200 bg-white px-4 py-3 shadow-sm dark:border-arel-800 dark:bg-arel-900/60">
          {(rewritten || meta?.reused_previous) && (
            <div className="mb-2 flex items-start gap-1.5 text-xs text-slate-500 dark:text-slate-400">
              <Search size={13} className="mt-0.5 shrink-0" />
              <span>
                {meta?.reused_previous ? 'Önceki soru yeniden cevaplandı: ' : 'Aranan: '}
                <span className="italic">{meta?.standalone_query}</span>
              </span>
            </div>
          )}
          {streaming && !message.content ? (
            <div className="flex items-center gap-2 py-1 text-sm text-slate-500 dark:text-slate-400">
              <Sparkles size={15} className="animate-pulse text-gold-500" />
              {meta ? 'Cevap hazırlanıyor…' : 'Yönetmelik ve yönergelerde aranıyor…'}
            </div>
          ) : (
            <div ref={answerRef} className={clsx(streaming && 'typing-cursor')}>
              <Markdown text={numbered.markdown} onCite={openByIndex} />
            </div>
          )}
          {provider === 'koruma' && (
            <p className="mt-2 inline-flex items-center gap-1.5 rounded-lg bg-slate-100 px-2.5 py-1 text-[11.5px] font-medium text-slate-600 dark:bg-arel-800 dark:text-slate-300">
              <ShieldCheck size={13} className="text-emerald-600 dark:text-emerald-400" />
              Güvenlik filtresi bu isteği yapay zekâya iletmeden engelledi.
            </p>
          )}
          {message.status === 'error' && (
            <div className="mt-2 flex items-center gap-2 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700 dark:bg-rose-900/30 dark:text-rose-200">
              <AlertTriangle size={15} /> {message.error ?? 'Bir hata oluştu.'}
            </div>
          )}
          <SourceList groups={numbered.groups} onOpen={onOpenSource} />
        </div>

        {message.status === 'done' && message.content && (
          <div className="mt-1 flex flex-wrap items-center gap-x-1 gap-y-1">
            {!readOnly && <FeedbackButtons messageId={message.done?.message_id} sessionId={sessionId} />}
            <div className="ml-auto flex items-center gap-0.5">
              <button type="button" onClick={() => void copy()} className={iconButton} title="Cevabı kaynaklarıyla kopyala">
                {copied ? <Check size={13} className="text-emerald-600" /> : <Copy size={13} />}
                <span className="hidden sm:inline">{copied ? 'Kopyalandı' : 'Kopyala'}</span>
              </button>
              <button
                type="button"
                onClick={() => printAnswer(question ?? '', answerRef.current?.innerHTML ?? '', numbered.groups)}
                className={iconButton}
                title="Yazdır veya PDF olarak kaydet"
              >
                <Printer size={13} />
                <span className="hidden sm:inline">Yazdır</span>
              </button>
              {canSpeak && (
                <button
                  type="button"
                  onClick={toggleSpeech}
                  className={clsx(iconButton, speaking && 'text-arel-700 dark:text-gold-200')}
                  title={speaking ? 'Okumayı durdur' : 'Cevabı sesli dinle'}
                  aria-pressed={speaking}
                >
                  {speaking ? <VolumeX size={13} /> : <Volume2 size={13} />}
                  <span className="hidden sm:inline">{speaking ? 'Durdur' : 'Dinle'}</span>
                </button>
              )}
              {provider && (
                <span className="ml-1 text-[11px] text-slate-500">
                  {providerLabel(provider)}
                  {message.done?.cached ? ' · önbellek' : ''}
                  {message.done?.latency_ms ? ` · ${(message.done.latency_ms / 1000).toFixed(1)} sn` : ''}
                </span>
              )}
            </div>
          </div>
        )}

        {!readOnly && message.status === 'done' && tool && provider !== 'sohbet' && (
          <Link
            to={tool.to}
            className="mt-2 inline-flex items-center gap-1.5 rounded-full border border-arel-200 bg-arel-50 px-3 py-1 text-[12.5px] font-semibold text-arel-700 transition hover:border-gold-400 dark:border-arel-700 dark:bg-arel-800/50 dark:text-gold-200"
          >
            <Calculator size={14} /> {tool.label}
          </Link>
        )}

        {!readOnly && isLast && !busy && message.suggestions && message.suggestions.length > 0 && (
          <div className="mt-2.5 flex flex-col gap-1.5 sm:flex-row sm:flex-wrap" aria-label="Önerilen sorular">
            {message.suggestions.map((suggestion) => (
              <button
                key={suggestion}
                type="button"
                onClick={() => onAsk(suggestion)}
                className="group inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-3 py-1.5 text-left text-[13px] text-slate-600 shadow-sm transition hover:border-gold-400 hover:text-arel-700 dark:border-arel-700 dark:bg-arel-900/70 dark:text-slate-300 dark:hover:border-gold-500/60 dark:hover:text-gold-200"
              >
                <CornerDownRight size={13} className="shrink-0 text-gold-500" />
                {suggestion}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
