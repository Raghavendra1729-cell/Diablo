import { Outlet } from 'react-router'
import { Header } from '@/components/Header'

export default function Layout() {
  return (
    <div className="h-dvh flex flex-col bg-paper text-ink">
      <Header />
      <Outlet />
    </div>
  )
}
