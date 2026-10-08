import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowUp, Mic, Square } from 'lucide-react'
import clsx from 'clsx'
import { recognitionConstructor, type RecognitionLike } from '../../lib/speech'

interface Props {
  busy: boolean
  onSend: (text: string) => void
  onStop: () => void
}

/** Soru giriş alanı: Enter gönderir, Shift+Enter yeni satır; mikrofonla Türkçe konuşarak da yazılabilir. */
export function ChatInput({ busy, onSend, onStop }: Props) {
  const [text, setText] = useState('')
  const [listening, setListening] = useState(false)
  const [micError, setMicError] = useState<string | null>(null)
  const ref = useRef<HTMLTextAreaElement>(null)
  const recognitionRef = useRef<RecognitionLike | null>(null)
  const Recognition = useMemo(() => recognitionConstructor(), [])

  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`
  }, [text])

  useEffect(() => () => recognitionRef.current?.abort(), [])

  const submit = () => {
    if (!text.trim() || busy) return
    recognitionRef.current?.stop()
    onSend(text)
    setText('')
  }

  const toggleMic = () => {
    if (!Recognition) return
    if (listening) {
      recognitionRef.current?.stop()
      return
    }
    setMicError(null)
    const recognition = new Recognition()
    recognition.lang = 'tr-TR'
    recognition.interimResults = true
    recognition.continuous = false
    const prefix = text.trim() ? `${text.trimEnd()} ` : ''
    recognition.onresult = (event) => {
      let spoken = ''
      for (let i = 0; i < event.results.length; i++) spoken += event.results[i][0].transcript
      setText(prefix + spoken)
    }
    recognition.onerror = (event) => {
      if (event.error === 'not-allowed' || event.error === 'service-not-allowed') {
        setMicError('Mikrofon izni verilmedi.')
      } else if (event.error === 'no-speech') {
        setMicError('Ses algılanamadı, tekrar deneyin.')
      } else if (event.error !== 'aborted') {
        setMicError('Ses tanıma kullanılamadı.')
      }
    }
    recognition.onend = () => {
      setListening(false)
      recognitionRef.current = null
      ref.current?.focus()
    }
    recognitionRef.current = recognition
    recognition.start()
    setListening(true)
  }

  return (
    <div>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
        className={clsx(
          'flex items-end gap-2 rounded-2xl border bg-white p-2 shadow-lg shadow-arel-900/5 dark:bg-arel-900',
          listening
            ? 'border-rose-300 ring-2 ring-rose-200 dark:border-rose-500/60 dark:ring-rose-500/20'
            : 'border-slate-300 focus-within:border-gold-400 dark:border-arel-700',
        )}
      >
        <textarea
          ref={ref}
          rows={1}
          value={text}
          maxLength={1000}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              submit()
            }
          }}
          placeholder={listening ? 'Dinliyorum… konuşabilirsiniz' : 'Sorunu yaz… (ör. Bütünleme sınavına kimler girebilir?)'}
          className="thin-scroll max-h-40 flex-1 resize-none bg-transparent px-2 py-2 text-[15px] outline-none placeholder:text-slate-400"
          aria-label="Sorunuz"
        />
        {Recognition && !busy && (
          <button
            type="button"
            onClick={toggleMic}
            className={clsx(
              'flex h-10 w-10 shrink-0 items-center justify-center rounded-xl transition',
              listening
                ? 'animate-pulse bg-rose-500 text-white'
                : 'text-slate-500 hover:bg-slate-100 hover:text-arel-700 dark:text-slate-400 dark:hover:bg-arel-800 dark:hover:text-gold-200',
            )}
            aria-label={listening ? 'Dinlemeyi durdur' : 'Sesle sor'}
            aria-pressed={listening}
            title={listening ? 'Dinlemeyi durdur' : 'Sesle sor (Türkçe)'}
          >
            <Mic size={18} />
          </button>
        )}
        {busy ? (
          <button
            type="button"
            onClick={onStop}
            className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-slate-200 text-slate-700 transition hover:bg-slate-300 dark:bg-arel-800 dark:text-slate-200"
            aria-label="Durdur"
            title="Durdur"
          >
            <Square size={15} />
          </button>
        ) : (
          <button
            type="submit"
            disabled={!text.trim()}
            className={clsx(
              'flex h-10 w-10 shrink-0 items-center justify-center rounded-xl transition',
              text.trim()
                ? 'bg-arel-700 text-white hover:bg-arel-600 dark:bg-gold-500 dark:text-arel-950 dark:hover:bg-gold-400'
                : 'bg-slate-100 text-slate-400 dark:bg-arel-800 dark:text-slate-500',
            )}
            aria-label="Gönder"
            title="Gönder"
          >
            <ArrowUp size={18} />
          </button>
        )}
      </form>
      {micError && <p className="mt-1 px-2 text-xs text-rose-600 dark:text-rose-300">{micError}</p>}
    </div>
  )
}
