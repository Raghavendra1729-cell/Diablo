import { Route, Routes } from 'react-router'
import Layout from './components/Layout'
import { NewVersion } from './components/NewVersion'
import { lazyPart } from './lib/lazyPart'
import ChatPage from './pages/ChatPage'

const MissingPage = () => (
  <main className="flex-1 p-6">
    <NewVersion />
  </main>
)

const MatchPage = lazyPart(() => import('./pages/MatchPage').then((m) => m.default), MissingPage, { mayReload: true })
const StatusPage = lazyPart(() => import('./pages/StatusPage').then((m) => m.default), MissingPage, { mayReload: true })

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<ChatPage />} />
        <Route path="/match" element={<MatchPage />} />
        <Route path="/status" element={<StatusPage />} />
        <Route path="*" element={<ChatPage />} />
      </Route>
    </Routes>
  )
}
