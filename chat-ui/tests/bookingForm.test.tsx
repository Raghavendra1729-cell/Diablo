// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { BookingForm, confirmationText } from '@/components/widgets/BookingForm'
import { BookingReceipt } from '@/components/widgets/BookingReceipt'

// The date field refuses days before today, so the tests need a fixed today.
beforeEach(() => vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-15T06:00:00Z') }))

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

function fill() {
  fireEvent.change(screen.getByLabelText('Your name'), { target: { value: 'Asha' } })
  fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'asha@example.com' } })
}

describe('BookingForm', () => {
  it('hides Submit until a slot is picked, then confirms with the exact text', () => {
    const onConfirm = vi.fn()
    render(<BookingForm date="2026-12-20" slots={['10:00', '11:00']} onConfirm={onConfirm} disabled={false} />)
    expect(screen.getByText(/^Pick a time on Sun,? 20 Dec$/)).toBeTruthy()
    expect(screen.queryByText('Review booking')).toBeNull()
    fireEvent.click(screen.getByText('11:00'))
    fill()
    fireEvent.click(screen.getByText('Review booking'))
    expect(onConfirm).toHaveBeenCalledWith(confirmationText('2026-12-20', '11:00', 'Asha', 'asha@example.com'))
  })

  it('does not confirm once the form is disabled', () => {
    const onConfirm = vi.fn()
    const { rerender } = render(<BookingForm date="2026-12-20" slots={['10:00']} onConfirm={onConfirm} disabled={false} />)
    fireEvent.click(screen.getByText('10:00'))
    fill()
    rerender(<BookingForm date="2026-12-20" slots={['10:00']} onConfirm={onConfirm} disabled />)
    fireEvent.submit(screen.getByText('Review booking').closest('form')!)
    expect(onConfirm).not.toHaveBeenCalled()
  })

  it('loads slots for a chosen date', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ slots: ['09:30'] }), { status: 200 })))
    render(<BookingForm onConfirm={() => {}} disabled={false} />)
    fireEvent.change(screen.getByLabelText('Date'), { target: { value: '2026-12-21' } })
    expect(await screen.findByText('09:30')).toBeTruthy()
  })

  it('says when a date has no open times', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ slots: [] }), { status: 200 })))
    render(<BookingForm onConfirm={() => {}} disabled={false} />)
    fireEvent.change(screen.getByLabelText('Date'), { target: { value: '2026-12-21' } })
    await waitFor(() => expect(screen.getByText('No open times on this date. Try another day.')).toBeTruthy())
  })

  it('lets the visitor leave the offered day and look at another', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ slots: ['09:30'] }), { status: 200 })))
    render(<BookingForm date="2026-12-20" slots={['10:00']} onConfirm={() => {}} disabled={false} />)
    fireEvent.click(screen.getByText('10:00'))
    fireEvent.change(screen.getByLabelText('Date'), { target: { value: '2026-12-21' } })
    expect(await screen.findByText('09:30')).toBeTruthy()
    expect(screen.queryByText('10:00')).toBeNull()
    expect(screen.queryByText('Review booking')).toBeNull()
  })

  it('has no Cal.com badge', () => {
    const { container } = render(<BookingForm date="2026-12-20" slots={['10:00']} onConfirm={() => {}} disabled={false} />)
    expect(container.textContent).not.toContain('Cal.com')
  })
})

describe('BookingReceipt', () => {
  it('says Booked and shows the email', () => {
    render(<BookingReceipt details={{ booking_id: '1', date: '2026-12-20', time: '10:00', email: 'asha@example.com' } as never} />)
    expect(screen.getByText('Booked')).toBeTruthy()
    expect(screen.getByText('asha@example.com')).toBeTruthy()
    expect(screen.getByText('10:00 IST')).toBeTruthy()
  })
})
