import { useEffect, useRef, useState } from 'react'
import { ArrowUp, Square } from 'lucide-react'
import clsx from 'clsx'

interface Props {
  busy: boolean
  onSend: (text: string) => void
  onStop: () => void
}

/** Soru giriş alanı: Enter gönderir, Shift+Enter yeni satır. */
export function ChatInput({ busy, onSend, onStop }: Props) {
  const [text, setText] = useState('')
  const ref = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`
  }, [text])

  const submit = () => {
    if (!text.trim() || busy) return
    onSend(text)
    setText('')
  }

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
      className="flex items-end gap-2 rounded-2xl border border-slate-300 bg-white p-2 shadow-lg shadow-arel-900/5 focus-within:border-gold-400 dark:border-arel-700 dark:bg-arel-900"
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
        placeholder="Sorunu yaz… (ör. Bütünleme sınavına kimler girebilir?)"
        className="thin-scroll max-h-40 flex-1 resize-none bg-transparent px-2 py-2 text-[15px] outline-none placeholder:text-slate-400"
        aria-label="Sorunuz"
      />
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
  )
}
