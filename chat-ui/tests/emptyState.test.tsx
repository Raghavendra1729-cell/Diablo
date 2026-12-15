// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { EmptyState } from '@/components/chat/EmptyState'

afterEach(cleanup)

describe('EmptyState', () => {
  it('shows the tel link only when a number is set', () => {
    render(<EmptyState onSelect={() => {}} />)
    expect(screen.queryByRole('link')).toBeNull()
    cleanup()
    render(<EmptyState onSelect={() => {}} voiceNumber="+91 98765 43210" />)
    expect(screen.getByRole('link').getAttribute('href')).toBe('tel:+919876543210')
    cleanup()
    render(<EmptyState onSelect={() => {}} voiceNumber="call us" />)
    expect(screen.queryByRole('link')).toBeNull()
  })
})
