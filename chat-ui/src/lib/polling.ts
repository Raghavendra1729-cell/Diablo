// How often the page refreshes live data. Polling only runs while the tab is visible (see useFetched).
export const STATUS_POLL_MS = 60_000
export const LIVE_POLL_MS = 5 * 60_000
// useFetched never polls faster than this, whatever a caller asks for.
export const MIN_POLL_MS = 30_000
