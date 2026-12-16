import { createContext, useContext } from 'react'

// The header button and the chat page share whether the side panel sheet is open (below the lg breakpoint).
export interface PanelState {
  open: boolean
  setOpen: (open: boolean) => void
}

export const PanelContext = createContext<PanelState>({ open: false, setOpen: () => {} })

export const usePanel = () => useContext(PanelContext)
