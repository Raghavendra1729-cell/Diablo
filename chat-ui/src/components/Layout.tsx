import { Suspense } from 'react'
import { Outlet } from 'react-router'
import { Header } from '@/components/Header'

// Every page scrolls inside itself. The part that scrolls has to be `relative`: hidden text for screen readers is
// placed absolutely, and without that it makes the whole window scroll as well.
export default function Layout() {
  return (
    <div className="flex h-dvh flex-col bg-paper pr-[env(safe-area-inset-right)] pl-[env(safe-area-inset-left)] text-ink">
      <Header />
      <Suspense fallback={<main className="flex-1" aria-busy="true" />}>
        <Outlet />
      </Suspense>
    </div>
  )
}
