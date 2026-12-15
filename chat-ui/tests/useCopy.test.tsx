// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, renderHook } from '@testing-library/react'
import { useCopy } from '@/hooks/useCopy'

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('useCopy', () => {
  it('sets copied for two seconds, then clears it', async () => {
    vi.useFakeTimers()
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    const { result } = renderHook(() => useCopy())
    await act(async () => result.current.copy('hi'))
    expect(writeText).toHaveBeenCalledWith('hi')
    expect(result.current.copied).toBe(true)
    act(() => void vi.advanceTimersByTime(2000))
    expect(result.current.copied).toBe(false)
  })

  it('clears the timer on unmount', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('navigator', { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } })
    const { result, unmount } = renderHook(() => useCopy())
    await act(async () => result.current.copy('hi'))
    unmount()
    expect(vi.getTimerCount()).toBe(0)
  })
})
