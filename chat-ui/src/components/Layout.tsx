import { Suspense, useMemo, useState } from 'react'
import { Outlet, useMatch } from 'react-router'
import { Header } from '@/components/Header'
import { PanelContext } from '@/components/panel/PanelContext'

// Every page scrolls inside itself. The part that scrolls has to be `relative`: hidden text for screen readers is
// placed absolutely, and without that it makes the whole window scroll as well.
export default function Layout() {
  const [open, setOpen] = useState(false)
  const panel = useMemo(() => ({ open, setOpen }), [open])
  const onStatus = useMatch('/status') !== null

  return (
    <PanelContext value={panel}>
      <div className="flex h-dvh flex-col bg-paper pr-[env(safe-area-inset-right)] pl-[env(safe-area-inset-left)] text-ink">
        <Header onOpenPanel={onStatus ? undefined : () => setOpen(true)} />
        <Suspense fallback={<main className="flex-1" aria-busy="true" />}>
          <Outlet />
        </Suspense>
      </div>
    </PanelContext>
  )
}
