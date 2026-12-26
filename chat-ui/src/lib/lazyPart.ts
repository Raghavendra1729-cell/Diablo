import { lazy, type ComponentType } from 'react'
import { reloadPage } from './page'

const RELOADED = 'diablo.reloaded'

async function serverAnswers(): Promise<boolean> {
  try {
    return (await fetch('/health')).ok
  } catch {
    return false
  }
}

// True when a reload was started. The mark in sessionStorage allows one, until the part has loaded again.
// Without storage there is no mark, so there is no reload; and none while the server is away, because that
// would swap a working page for the browser's own error page.
async function reloadOnce(): Promise<boolean> {
  try {
    if (sessionStorage.getItem(RELOADED) || !(await serverAnswers())) return false
    sessionStorage.setItem(RELOADED, '1')
  } catch {
    return false
  }
  reloadPage()
  return true
}

function clearMark() {
  try {
    sessionStorage.removeItem(RELOADED)
  } catch {
    // No storage, so there was no mark.
  }
}

// A part of the app in a file of its own. A deploy removes the files of the old build, so a tab that was open
// before it cannot load them any more. `Missing` is then shown in place of the part and the rest of the page stays.
export function lazyPart<P extends object>(
  load: () => Promise<ComponentType<P>>,
  Missing: ComponentType<P>,
  { mayReload = false } = {},
) {
  return lazy(async (): Promise<{ default: ComponentType<P> }> => {
    try {
      const part = await load()
      if (mayReload) clearMark()
      return { default: part }
    } catch {
      // The page is going away, so there is nothing to show any more.
      if (mayReload && (await reloadOnce())) return new Promise(() => {})
      return { default: Missing }
    }
  })
}
