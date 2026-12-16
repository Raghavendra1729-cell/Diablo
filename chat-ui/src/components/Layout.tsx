import { useMemo, useState } from 'react'
import { Outlet, useMatch } from 'react-router'
import { Header } from '@/components/Header'
import { PanelContext } from '@/components/panel/PanelContext'

export default function Layout() {
  const [open, setOpen] = useState(false)
  const panel = useMemo(() => ({ open, setOpen }), [open])
  const onStatus = useMatch('/status') !== null

  return (
    <PanelContext value={panel}>
      <div className="flex h-dvh flex-col bg-paper pr-[env(safe-area-inset-right)] pl-[env(safe-area-inset-left)] text-ink">
        <Header onOpenPanel={onStatus ? undefined : () => setOpen(true)} />
        <Outlet />
      </div>
    </PanelContext>
  )
}
