export function UserMessage({ text }: { text: string }) {
  return (
    <div className="flex justify-end">
      <p className="max-w-[80%] whitespace-pre-wrap break-words rounded-box border border-line bg-surface px-3 py-2 text-base text-ink">
        {text}
      </p>
    </div>
  )
}
