// Bir soru-cevabı kaynaklarıyla birlikte yazdırılabilir (veya "PDF olarak kaydet") sayfada açar.

import type { SourceGroup } from './citations'

const esc = (text: string) =>
  text.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!)

export function printAnswer(question: string, answerHtml: string, groups: SourceGroup[]): boolean {
  const win = window.open('', '_blank', 'width=820,height=900')
  if (!win) return false
  const date = new Intl.DateTimeFormat('tr-TR', { dateStyle: 'long', timeStyle: 'short' }).format(new Date())
  const sources = groups
    .map((g) => {
      const where = g.locators.length ? ` — ${esc(g.locators.join(', '))}` : g.date ? ` — ${esc(g.date)}` : ''
      const url = g.url ? `<div class="url">${esc(g.url)}</div>` : ''
      return `<li><strong>${esc(g.title)}</strong>${where}${url}</li>`
    })
    .join('')
  win.document.write(`<!doctype html>
<html lang="tr"><head><meta charset="utf-8"><title>AREL Asistan — ${esc(question)}</title>
<style>
  body { font-family: "Segoe UI", Roboto, Arial, sans-serif; color: #1e293b; max-width: 720px; margin: 32px auto; padding: 0 24px; line-height: 1.55; }
  header { display: flex; align-items: center; gap: 14px; border-bottom: 2px solid #b59556; padding-bottom: 12px; margin-bottom: 20px; }
  header img { width: 52px; height: 52px; }
  header h1 { margin: 0; font-size: 20px; color: #00326e; }
  header p { margin: 2px 0 0; font-size: 12px; color: #64748b; }
  h2 { font-size: 13px; text-transform: uppercase; letter-spacing: .06em; color: #82693a; margin: 22px 0 6px; }
  .q { font-size: 16px; font-weight: 600; margin: 0; }
  .answer p, .answer li { font-size: 14.5px; }
  .cite-badge { border: 0; background: none; padding: 0 1px; font-size: 10px; font-weight: 700; color: #00326e; vertical-align: super; }
  .cite-badge::before { content: "["; } .cite-badge::after { content: "]"; }
  ol { padding-left: 22px; } ol li { margin-bottom: 6px; font-size: 13px; }
  .url { color: #64748b; font-size: 11.5px; word-break: break-all; }
  footer { margin-top: 28px; border-top: 1px solid #e2e8f0; padding-top: 10px; font-size: 11px; color: #64748b; }
  @media print { body { margin: 0 auto; } }
</style></head><body>
<header><img src="${location.origin}/arel-amblem.png" alt=""><div><h1>AREL Asistan</h1>
<p>İstanbul Arel Üniversitesi Yönetmelik ve Bilgi Asistanı · ${esc(date)}</p></div></header>
<h2>Soru</h2><p class="q">${esc(question)}</p>
<h2>Cevap</h2><div class="answer">${answerHtml}</div>
${sources ? `<h2>Kaynaklar</h2><ol>${sources}</ol>` : ''}
<footer>Bu cevap İstanbul Arel Üniversitesi'nin resmi belgelerine dayanır ancak resmi bir onay niteliği taşımaz.
Kesin bilgi için Öğrenci İşleri Ofisi'ne başvurunuz.</footer>
<script>window.addEventListener('load', function () { setTimeout(function () { window.print() }, 250) })</script>
</body></html>`)
  win.document.close()
  return true
}
