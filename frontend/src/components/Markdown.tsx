import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import clsx from 'clsx'

// Cevaplardaki [Belge, Madde X] / [Duyuru, tarih] / [Sayfa adı] kaynak etiketlerini görsel olarak
// vurgulamak için metni Markdown'a dönüştürmeden önce satır içi kod biçimine çeviriyoruz.
// Markdown bağlantıları ([metin](url)) ve onay kutuları ([ ] / [x]) dokunulmadan kalır.
function highlightCitations(text: string): string {
  return text.replace(/\[([^\[\]\n`]{3,200})\](?!\()/g, '`⟦$1⟧`')
}

export function Markdown({ text, className }: { text: string; className?: string }) {
  return (
    <div
      className={clsx(
        'prose prose-slate max-w-none text-[15px] leading-relaxed dark:prose-invert',
        'prose-p:my-2 prose-ul:my-2 prose-ol:my-2 prose-li:my-0.5 prose-headings:mt-3 prose-headings:mb-2',
        'prose-blockquote:border-l-gold-500 prose-blockquote:text-slate-600 dark:prose-blockquote:text-slate-300',
        'prose-code:rounded prose-code:bg-arel-50 prose-code:px-1 prose-code:py-0.5 prose-code:font-sans prose-code:text-[12.5px] prose-code:font-medium prose-code:text-arel-700',
        'prose-code:before:content-none prose-code:after:content-none',
        'dark:prose-code:bg-arel-800/70 dark:prose-code:text-gold-200',
        'prose-a:text-arel-600 dark:prose-a:text-gold-300',
        className,
      )}
    >
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{highlightCitations(text)}</ReactMarkdown>
    </div>
  )
}
