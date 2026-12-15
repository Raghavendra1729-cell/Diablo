import { Outlet } from 'react-router'
import { Header } from '@/components/Header'

export default function Layout() {
  return (
    <div className="flex h-dvh flex-col bg-paper pr-[env(safe-area-inset-right)] pl-[env(safe-area-inset-left)] text-ink">
      <Header />
      <Outlet />
    </div>
  )
}
