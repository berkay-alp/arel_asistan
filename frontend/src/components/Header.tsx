import { useState } from 'react'
import { Calculator, Library, Moon, Sun, MessageSquareText, LayoutDashboard } from 'lucide-react'
import { NavLink } from 'react-router-dom'
import clsx from 'clsx'
import { APP_VERSION } from '../version'
import { Logo, WordmarkLogo } from './Logo'
import { ReleaseNotes } from './ReleaseNotes'

interface Props {
  theme: 'light' | 'dark'
  onToggleTheme: () => void
}

export function Header({ theme, onToggleTheme }: Props) {
  const [notesOpen, setNotesOpen] = useState(false)
  const linkClass = ({ isActive }: { isActive: boolean }) =>
    clsx(
      'inline-flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-sm font-medium transition sm:px-3',
      isActive
        ? 'bg-white/15 text-white'
        : 'text-arel-100 hover:bg-white/10 hover:text-white',
    )
  return (
    <header className="sticky top-0 z-30 border-b border-gold-500/40 bg-arel-700 text-white shadow-sm dark:bg-arel-900">
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-3 px-4">
        <NavLink to="/" className="flex items-center gap-2.5" aria-label="AREL Asistan ana sayfa">
          <Logo size={34} className="sm:hidden" />
          <span className="hidden sm:block">
            <WordmarkLogo height={34} />
          </span>
          <span className="hidden h-7 w-px bg-gold-400/50 sm:block" aria-hidden="true" />
          <div className="leading-tight">
            <div className="text-[15px] font-bold tracking-tight">
              <span className="sm:hidden">AREL </span>Asistan
            </div>
            <div className="hidden text-[11px] text-gold-300 sm:block">Yönetmelik ve Bilgi Asistanı</div>
          </div>
        </NavLink>
        <button
          type="button"
          onClick={() => setNotesOpen(true)}
          className="hidden rounded-full border border-gold-400/50 px-2 py-0.5 text-[11px] font-bold text-gold-200 transition hover:bg-white/10 sm:inline-flex"
          title="Sürüm notları"
          aria-label={`Sürüm ${APP_VERSION}: sürüm notlarını aç`}
        >
          {APP_VERSION}
        </button>
        <nav className="ml-auto flex items-center gap-1">
          <NavLink to="/" end className={linkClass} aria-label="Sohbet">
            <MessageSquareText size={16} />
            <span className="hidden sm:inline">Sohbet</span>
          </NavLink>
          <NavLink to="/kutuphane" className={linkClass} aria-label="Kütüphane">
            <Library size={16} />
            <span className="hidden sm:inline">Kütüphane</span>
          </NavLink>
          <NavLink to="/araclar" className={linkClass} aria-label="Araçlar">
            <Calculator size={16} />
            <span className="hidden sm:inline">Araçlar</span>
          </NavLink>
          <NavLink to="/admin" className={linkClass} aria-label="Yönetim">
            <LayoutDashboard size={16} />
            <span className="hidden sm:inline">Yönetim</span>
          </NavLink>
          <button
            type="button"
            onClick={onToggleTheme}
            className="ml-1 rounded-lg p-2 text-arel-100 transition hover:bg-white/10 hover:text-white"
            aria-label={theme === 'dark' ? 'Açık temaya geç' : 'Koyu temaya geç'}
            title={theme === 'dark' ? 'Açık tema' : 'Koyu tema'}
          >
            {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
          </button>
        </nav>
      </div>
      <ReleaseNotes open={notesOpen} onClose={() => setNotesOpen(false)} />
    </header>
  )
}
