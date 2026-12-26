import { lazy } from 'react'
import { Route, Routes } from 'react-router'
import Layout from './components/Layout'
import ChatPage from './pages/ChatPage'

const StatusPage = lazy(() => import('./pages/StatusPage'))

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<ChatPage />} />
        <Route path="/status" element={<StatusPage />} />
        <Route path="*" element={<ChatPage />} />
      </Route>
    </Routes>
  )
}
