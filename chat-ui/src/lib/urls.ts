export function safeUrl(url: string, { allowMailto = false } = {}): string | null {
  try {
    const parsed = new URL(url)
    const ok = parsed.protocol === 'https:' || parsed.protocol === 'http:' || (allowMailto && parsed.protocol === 'mailto:')
    return ok ? parsed.href : null
  } catch {
    return null
  }
}
