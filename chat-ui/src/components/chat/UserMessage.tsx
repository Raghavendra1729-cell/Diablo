export function UserMessage({ text }: { text: string }) {
  return (
    <div className="flex animate-receipt-in justify-end">
      <p className="max-w-[85%] whitespace-pre-wrap break-words rounded-box rounded-br-[4px] bg-ink px-4 py-2.5 text-base text-paper sm:max-w-[75%]">
        {text}
      </p>
    </div>
  )
}
