import { Suspense } from 'react'
import { NewVersion } from '@/components/NewVersion'
import { Sheet } from '@/components/Sheet'
import { lazyPart } from '@/lib/lazyPart'

interface Props {
  requestId: string
  onClose: () => void
}

const TITLE = 'How this was answered'

const Missing = ({ onClose }: Props) => (
  <Sheet title={TITLE} onClose={onClose}>
    <NewVersion />
  </Sheet>
)

const Drawer = lazyPart<Props>(() => import('./TraceDrawer').then((m) => m.TraceDrawer), Missing)

export function LazyTraceDrawer(props: Props) {
  return (
    <Suspense>
      <Drawer {...props} />
    </Suspense>
  )
}
