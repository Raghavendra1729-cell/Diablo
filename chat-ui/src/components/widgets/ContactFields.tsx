import { useId } from 'react'
import { inputClass } from './inputStyle'

interface Props {
  name: string
  email: string
  disabled?: boolean
  onName: (v: string) => void
  onEmail: (v: string) => void
}

export function ContactFields({ name, email, disabled, onName, onEmail }: Props) {
  const nameId = useId()
  const emailId = useId()
  return (
    <>
      <div>
        <label htmlFor={nameId} className="block text-sm font-semibold mb-1">
          Your name
        </label>
        <input
          id={nameId}
          type="text"
          required
          disabled={disabled}
          value={name}
          onChange={(e) => onName(e.target.value)}
          className={inputClass}
        />
      </div>
      <div>
        <label htmlFor={emailId} className="block text-sm font-semibold mb-1">
          Email
        </label>
        <input
          id={emailId}
          type="email"
          required
          disabled={disabled}
          value={email}
          onChange={(e) => onEmail(e.target.value)}
          className={inputClass}
        />
      </div>
    </>
  )
}
