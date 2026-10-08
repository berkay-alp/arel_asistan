import { Moon, Sun, MessageSquareText, LayoutDashboard } from 'lucide-react'
import { NavLink } from 'react-router-dom'
import clsx from 'clsx'
import { Logo } from './Logo'

interface Props {
  theme: 'light' | 'dark'
  onToggleTheme: () => void
}

export function Header({ theme, onToggleTheme }: Props) {
  const linkClass = ({ isActive }: { isActive: boolean }) =>
    clsx(
      'inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition',
      isActive
        ? 'bg-white/15 text-white'
        : 'text-arel-100 hover:bg-white/10 hover:text-white',
    )
  return (
    <header className="sticky top-0 z-30 border-b border-gold-500/40 bg-arel-700 text-white shadow-sm dark:bg-arel-900">
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-3 px-4">
        <NavLink to="/" className="flex items-center gap-2.5">
          <Logo size={34} />
          <div className="leading-tight">
            <div className="text-[15px] font-bold tracking-tight">AREL Asistan</div>
            <div className="hidden text-[11px] text-gold-300 sm:block">Yönetmelik ve Bilgi Asistanı</div>
          </div>
        </NavLink>
        <nav className="ml-auto flex items-center gap-1">
          <NavLink to="/" end className={linkClass}>
            <MessageSquareText size={16} />
            <span className="hidden sm:inline">Sohbet</span>
          </NavLink>
          <NavLink to="/admin" className={linkClass}>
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
    </header>
  )
}
