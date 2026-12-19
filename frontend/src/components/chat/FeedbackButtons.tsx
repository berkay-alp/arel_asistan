import { useState } from 'react'
import { ThumbsDown, ThumbsUp, Send } from 'lucide-react'
import clsx from 'clsx'
import { api } from '../../api/client'

interface Props {
  messageId?: number
  sessionId: string | null
}

/** Her cevabın altındaki 👍/👎 butonları; 👎 sonrası isteğe bağlı yorum. */
export function FeedbackButtons({ messageId, sessionId }: Props) {
  const [rating, setRating] = useState<1 | -1 | null>(null)
  const [comment, setComment] = useState('')
  const [state, setState] = useState<'idle' | 'commenting' | 'sent' | 'error'>('idle')

  const submit = async (value: 1 | -1, text?: string) => {
    try {
      await api.feedback(messageId, sessionId, value, text)
      setState('sent')
    } catch {
      setState('error')
    }
  }

  const choose = (value: 1 | -1) => {
    if (state === 'sent') return
    setRating(value)
    if (value === 1) void submit(1)
    else setState('commenting')
  }

  return (
    <div className="mt-2 flex flex-col gap-2">
      <div className="flex items-center gap-1 text-slate-500">
        <span className="mr-1 text-[11px]">Bu cevap yardımcı oldu mu?</span>
        <button
          type="button"
          onClick={() => choose(1)}
          disabled={state === 'sent'}
          className={clsx(
            'rounded-md p-1.5 transition hover:bg-emerald-50 hover:text-emerald-600 dark:hover:bg-emerald-900/30',
            rating === 1 && 'bg-emerald-50 text-emerald-600 dark:bg-emerald-900/30',
          )}
          aria-label="Faydalı"
        >
          <ThumbsUp size={15} />
        </button>
        <button
          type="button"
          onClick={() => choose(-1)}
          disabled={state === 'sent'}
          className={clsx(
            'rounded-md p-1.5 transition hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-900/30',
            rating === -1 && 'bg-rose-50 text-rose-600 dark:bg-rose-900/30',
          )}
          aria-label="Faydalı değil"
        >
          <ThumbsDown size={15} />
        </button>
        {state === 'sent' && <span className="ml-1 text-[11px] text-emerald-600">Teşekkürler, geri bildiriminiz kaydedildi.</span>}
        {state === 'error' && <span className="ml-1 text-[11px] text-rose-600">Kaydedilemedi.</span>}
      </div>
      {state === 'commenting' && (
        <form
          className="fade-in flex items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            void submit(-1, comment)
          }}
        >
          <input
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Ne eksik ya da yanlıştı? (isteğe bağlı)"
            maxLength={2000}
            className="flex-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm outline-none focus:border-gold-400 dark:border-arel-700 dark:bg-arel-900"
          />
          <button
            type="submit"
            aria-label="Geri bildirimi gönder"
            className="inline-flex items-center gap-1 rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-500"
          >
            <Send size={13} /> Gönder
          </button>
        </form>
      )}
    </div>
  )
}
