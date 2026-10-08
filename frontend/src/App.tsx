import { Suspense, lazy } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Header } from './components/Header'
import { useTheme } from './hooks/useTheme'
import { ChatPage } from './pages/ChatPage'

// Sohbet dışındaki sayfalar ayrı parçalar halinde, ihtiyaç olunca yüklenir (ilk açılış hızlı kalsın)
const ToolsPage = lazy(() => import('./pages/ToolsPage').then((m) => ({ default: m.ToolsPage })))
const LibraryPage = lazy(() => import('./pages/LibraryPage').then((m) => ({ default: m.LibraryPage })))
const DocumentPage = lazy(() => import('./pages/DocumentPage').then((m) => ({ default: m.DocumentPage })))
const AdminPage = lazy(() => import('./pages/AdminPage').then((m) => ({ default: m.AdminPage })))
const SharedChatPage = lazy(() => import('./pages/SharedChatPage').then((m) => ({ default: m.SharedChatPage })))

export default function App() {
  const { theme, toggle } = useTheme()
  return (
    <BrowserRouter>
      <Header theme={theme} onToggleTheme={toggle} />
      <Suspense fallback={<p className="p-8 text-center text-sm text-slate-500">Yükleniyor…</p>}>
        <Routes>
          <Route path="/" element={<ChatPage />} />
          <Route path="/kutuphane" element={<LibraryPage />} />
          <Route path="/kutuphane/:id" element={<DocumentPage />} />
          <Route path="/araclar" element={<ToolsPage />} />
          <Route path="/admin" element={<AdminPage />} />
          <Route path="/paylasim/:id" element={<SharedChatPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  )
}
