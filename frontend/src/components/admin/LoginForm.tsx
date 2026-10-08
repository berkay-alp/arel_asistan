import { useState } from 'react'
import { KeyRound, LogIn } from 'lucide-react'
import { api } from '../../api/client'
import { Logo } from '../Logo'

/** Yönetim paneli girişi: ADMIN_TOKEN doğrulanır ve tarayıcıda saklanır. */
export function LoginForm({ onLogin }: { onLogin: (token: string) => void }) {
  const [token, setToken] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  const submit = async () => {
    setLoading(true)
    setError(null)
    try {
      await api.verify(token.trim())
      onLogin(token.trim())
    } catch {
      setError('Anahtar geçersiz. .env dosyasındaki ADMIN_TOKEN değerini girin.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="flex min-h-[calc(100dvh-3.5rem)] items-center justify-center px-4">
      <form
        onSubmit={(e) => {
          e.preventDefault()
          void submit()
        }}
        className="fade-in w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-lg dark:border-arel-800 dark:bg-arel-900"
      >
        <div className="mb-5 flex flex-col items-center text-center">
          <Logo size={52} />
          <h1 className="mt-3 text-lg font-bold text-slate-900 dark:text-white">Yönetim Paneli</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">Devam etmek için yönetici anahtarını girin.</p>
        </div>
        <label className="mb-1 block text-xs font-semibold text-slate-600 dark:text-slate-300" htmlFor="token">
          Yönetici anahtarı (ADMIN_TOKEN)
        </label>
        <div className="flex items-center gap-2 rounded-xl border border-slate-300 px-3 focus-within:border-gold-400 dark:border-arel-700">
          <KeyRound size={16} className="text-slate-400" />
          <input
            id="token"
            type="password"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            className="w-full bg-transparent py-2.5 text-sm outline-none"
            autoFocus
          />
        </div>
        {error && <p className="mt-2 text-xs text-rose-600">{error}</p>}
        <button
          type="submit"
          disabled={!token.trim() || loading}
          className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-arel-700 py-2.5 text-sm font-semibold text-white transition hover:bg-arel-600 disabled:opacity-50 dark:bg-gold-500 dark:text-arel-950"
        >
          <LogIn size={16} /> {loading ? 'Kontrol ediliyor…' : 'Giriş yap'}
        </button>
      </form>
    </div>
  )
}
