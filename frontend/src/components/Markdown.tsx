import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import clsx from 'clsx'

interface Props {
  /** Markdown metni; numaralı atıflar [n](#kaynak-<index>) bağlantısı olarak gelir (bkz. lib/citations). */
  text: string
  className?: string
  /** Atıf numarasına tıklanınca ilgili kaynak parçasını açar. */
  onCite?: (sourceIndex: number) => void
}

export function Markdown({ text, className, onCite }: Props) {
  return (
    <div
      className={clsx(
        'prose prose-slate max-w-none text-[15px] leading-relaxed dark:prose-invert',
        'prose-p:my-2 prose-ul:my-2 prose-ol:my-2 prose-li:my-0.5 prose-headings:mt-3 prose-headings:mb-2',
        'prose-blockquote:border-l-gold-500 prose-blockquote:text-slate-600 dark:prose-blockquote:text-slate-300',
        // Eşleşmeyen kaynak etiketleri (⟦…⟧) silik, küçük bir etiket olarak görünür
        'prose-code:rounded prose-code:bg-slate-100 prose-code:px-1 prose-code:py-0.5 prose-code:font-sans prose-code:text-[11.5px] prose-code:font-normal prose-code:text-slate-500',
        'prose-code:before:content-none prose-code:after:content-none',
        'dark:prose-code:bg-arel-800/60 dark:prose-code:text-slate-400',
        'prose-a:text-arel-600 dark:prose-a:text-gold-300',
        className,
      )}
    >
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ href, children }) => {
            const match = href?.match(/^#kaynak-(\d+)$/)
            if (match) {
              const index = Number(match[1])
              return (
                <button
                  type="button"
                  onClick={() => onCite?.(index)}
                  className="cite-badge"
                  aria-label={`Kaynak ${String(children)}`}
                  title="Kaynağı göster"
                >
                  {children}
                </button>
              )
            }
            return (
              <a href={href} target="_blank" rel="noreferrer">
                {children}
              </a>
            )
          },
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  )
}
