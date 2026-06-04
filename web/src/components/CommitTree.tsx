import { Badge, Group, ScrollArea, Text, UnstyledButton } from '@mantine/core'
import type { Commit } from '../types'

export default function CommitTree({ commits, current, onPick }: {
  commits: Commit[]
  current: string | null
  onPick: (hash: string) => void
}) {
  return (
    <ScrollArea.Autosize mah={200}>
      {commits.map((c) => (
        <UnstyledButton
          key={c.hash}
          onClick={() => onPick(c.hash)}
          style={{
            display: 'block', width: '100%', padding: '5px 8px', borderRadius: 6,
            background: current === c.hash ? 'var(--mantine-color-indigo-light)' : undefined,
          }}
        >
          <Group gap={8} wrap="nowrap">
            <Badge variant="light" color="indigo" size="sm" style={{ fontFamily: 'monospace' }}>{c.short}</Badge>
            <Text size="sm" truncate style={{ flex: 1 }}>{c.subject}</Text>
            <Text size="xs" c="dimmed">{c.date}</Text>
          </Group>
        </UnstyledButton>
      ))}
    </ScrollArea.Autosize>
  )
}
