import { Badge, Card, Group, ScrollArea, Stack, Text } from '@mantine/core'
import type { DiffSet, TriageItem } from '../types'

const RISK_COLOR: Record<string, string> = { high: 'red', medium: 'orange', low: 'green' }
const RISK_LABEL: Record<string, string> = { high: '高', medium: '中', low: '低' }
const ORDER: Record<string, number> = { high: 0, medium: 1, low: 2 }

export default function HunkList({ diffset, items, selected, onSelect }: {
  diffset: DiffSet
  items: Record<string, TriageItem>
  selected: string | null
  onSelect: (id: string) => void
}) {
  let hunks = diffset.hunks
  if (Object.keys(items).length) {
    hunks = [...hunks].sort((a, b) => (ORDER[items[a.id]?.risk] ?? 3) - (ORDER[items[b.id]?.risk] ?? 3))
  }
  return (
    <ScrollArea.Autosize mah="58vh">
      <Stack gap={6}>
        {hunks.map((h) => {
          const it = items[h.id]
          const sel = selected === h.id
          return (
            <Card
              key={h.id} withBorder padding="xs" onClick={() => onSelect(h.id)}
              style={{
                cursor: 'pointer',
                borderLeft: `4px solid ${it ? `var(--mantine-color-${RISK_COLOR[it.risk]}-6)` : '#444'}`,
                opacity: it?.mechanical ? 0.6 : 1,
                outline: sel ? '2px solid var(--mantine-color-indigo-5)' : undefined,
              }}
            >
              <Group justify="space-between" gap={6} mb={2}>
                <Group gap={6}>
                  {it && <Badge color={RISK_COLOR[it.risk]} size="sm">{RISK_LABEL[it.risk]}</Badge>}
                  {it && <Text size="xs" c="dimmed">{it.category}</Text>}
                </Group>
                <Text size="xs" c="dimmed">+{h.added}/-{h.removed}</Text>
              </Group>
              <Text size="sm" fw={600} truncate>{h.file_path}</Text>
              {h.section && <Text size="xs" c="dimmed" style={{ fontFamily: 'monospace' }} truncate>{h.section}</Text>}
              {it?.reason && <Text size="xs" mt={2}>{it.reason}</Text>}
            </Card>
          )
        })}
      </Stack>
    </ScrollArea.Autosize>
  )
}
