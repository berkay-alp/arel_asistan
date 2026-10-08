import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Header } from './components/Header'
import { useTheme } from './hooks/useTheme'
import { AdminPage } from './pages/AdminPage'
import { ChatPage } from './pages/ChatPage'

export default function App() {
  const { theme, toggle } = useTheme()
  return (
    <BrowserRouter>
      <Header theme={theme} onToggleTheme={toggle} />
      <Routes>
        <Route path="/" element={<ChatPage />} />
        <Route path="/admin" element={<AdminPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
