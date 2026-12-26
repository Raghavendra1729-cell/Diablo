import type { ServiceStatus } from '@/api/types'
import { plural } from '@/lib/format'
import { toolLabel } from '@/lib/tools'
import { Meter } from './Meter'
import { Section } from './Section'

function leadFor(tools: ServiceStatus['tools']): string {
  if (tools?.calls_7d == null) return 'The tool calls could not be counted right now.'
  if (tools.calls_7d === 0) return 'No live lookups in the last 7 days.'
  return `${tools.ok_7d} of ${plural(tools.calls_7d, 'live lookup')} worked in the last 7 days.`
}

export function ToolsSection({ status }: { status: ServiceStatus }) {
  const rows = status.tools?.by_tool ?? []
  return (
    <Section title="Live lookups" lead={leadFor(status.tools)}>
      <p className="max-w-[60ch] text-sm text-muted">
        For ratings, recent pushes and free calendar times Diablo asks the source while it answers, not its index.
      </p>
      {rows.length > 0 && (
        <ul className="space-y-4">
          {rows.map((t) => (
            <Meter key={t.name} label={toolLabel(t.name)} share={t.calls ? t.ok / t.calls : null} value={`${t.ok} of ${t.calls}`} />
          ))}
        </ul>
      )}
    </Section>
  )
}
