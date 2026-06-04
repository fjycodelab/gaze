import { useState } from 'react'
import {
  Badge, Button, Collapse, Group, Loader, Paper, ScrollArea, Stack, Text, Textarea,
} from '@mantine/core'
import ReactMarkdown from 'react-markdown'
import { runWs } from '../api'
import type { AgentEv, DiffSet, Hunk } from '../types'

type Phase = 'idle' | 'global' | 'reading' | 'critiquing'
type Action = 'global_step' | 'read_step' | 'critique_step'
interface Step { role: 'you' | 'mentor' | 'divider'; text: string }

const PHASE_BADGE: Record<Exclude<Phase, 'idle'>, { label: string; color: string }> = {
  global: { label: '全局 · 机理导读', color: 'teal' },
  reading: { label: '专注 · 逐行带读', color: 'indigo' },
  critiquing: { label: '专注 · 弊端审视', color: 'orange' },
}

export default function ReadingPanel({ diffset, hunk }: { diffset: DiffSet; hunk: Hunk }) {
  const [phase, setPhase] = useState<Phase>('idle')
  const [steps, setSteps] = useState<Step[]>([])
  const [events, setEvents] = useState<AgentEv[]>([])
  const [busy, setBusy] = useState(false)
  const [q, setQ] = useState('')

  async function step(action: Action, userMsg: string, display: string | null, restart = false) {
    if (busy) return
    setBusy(true)
    if (display) setSteps((s) => [...s, { role: 'you', text: display }])
    setEvents([])
    const acc: AgentEv[] = []
    try {
      await runWs(
        { action, diffset_id: diffset.diffset_id, hunk_id: hunk.id, user_msg: userMsg, restart },
        {
          onEvent: (e) => { acc.push(e); setEvents([...acc]) },
          onStep: (t) => setSteps((s) => [...s, { role: 'mentor', text: t }]),
          onError: (m) => setSteps((s) => [...s, { role: 'mentor', text: '⚠️ ' + m }]),
        },
      )
    } catch {
      /* onError 已反馈 */
    } finally {
      setBusy(false)
    }
  }

  const act: Action = phase === 'critiquing' ? 'critique_step' : phase === 'global' ? 'global_step' : 'read_step'
  const startGlobal = () => { setPhase('global'); setSteps([]); void step('global_step', '', null, true) }
  const startReading = () => { setPhase('reading'); setSteps([]); void step('read_step', '', null, true) }
  const enterCritique = () => {
    setPhase('critiquing')
    setSteps((s) => [...s, { role: 'divider', text: '—— 进入弊端审视 ——' }])
    void step('critique_step', '', null, true)
  }

  if (phase === 'idle') {
    return (
      <Stack gap="sm" mt="md">
        <Text fw={600} size="sm">选一种领读方式</Text>
        <Group>
          <Button variant="light" color="teal" onClick={startGlobal}>🌍 全局机理导读</Button>
          <Button onClick={startReading}>🔬 专注逐行细读</Button>
        </Group>
        <Text c="dimmed" size="xs">
          全局：先搞懂这个文件 / 模块整体是怎么运作的（宏观）。
          专注：盯着这块改动逐段逐行读（微观），读懂后还能继续看它有什么弊端。
          两档都是一步一停、可随时追问。
        </Text>
      </Stack>
    )
  }

  const badge = PHASE_BADGE[phase]

  return (
    <Stack gap="sm" mt="md">
      <Group gap="xs">
        <Badge variant="light" color={badge.color} size="lg">{badge.label}</Badge>
        <Button size="compact-xs" variant="subtle" color="gray"
          onClick={() => { setPhase('idle'); setSteps([]); setEvents([]) }}>↩ 换档</Button>
      </Group>

      <ScrollArea.Autosize mah="42vh">
        <Stack gap={8} p="xs" style={{ background: 'var(--mantine-color-dark-8)', borderRadius: 8 }}>
          {steps.map((s, i) =>
            s.role === 'divider' ? (
              <Text key={i} ta="center" size="xs" c="dimmed">{s.text}</Text>
            ) : (
              <Group key={i} justify={s.role === 'you' ? 'flex-end' : 'flex-start'}>
                <Paper
                  p="xs" radius="lg" shadow="xs" withBorder={s.role === 'mentor'}
                  style={{
                    maxWidth: '88%',
                    background: s.role === 'you' ? 'var(--mantine-color-indigo-6)' : 'var(--mantine-color-dark-6)',
                  }}
                >
                  {s.role === 'you'
                    ? <Text size="sm" c="white">{s.text}</Text>
                    : <div className="md"><ReactMarkdown>{s.text}</ReactMarkdown></div>}
                </Paper>
              </Group>
            ),
          )}
          {busy && steps[steps.length - 1]?.role !== 'mentor' && (
            <Group gap={6}><Loader size="xs" /><Text size="sm" c="dimmed">领读中…</Text></Group>
          )}
        </Stack>
      </ScrollArea.Autosize>

      <Collapse in={events.length > 0}>
        <Paper withBorder p="xs" radius="md" style={{ background: 'var(--mantine-color-dark-8)' }}>
          <Text size="xs" c="dimmed" mb={4}>领读过程（它读了什么 / 跑了什么）</Text>
          <Stack gap={2}>{events.map((e, i) => <EventLine key={i} e={e} />)}</Stack>
        </Paper>
      </Collapse>

      {!busy && (
        <Group gap="xs">
          <Button size="xs" onClick={() => step(act, '继续', '懂了，继续')}>✅ 懂了，继续</Button>
          <Button size="xs" variant="default"
            onClick={() => step(act, '这步我没太懂，请换个更简单的角度或打个比方再讲一遍', '没懂，换种讲法')}>🤔 没懂</Button>
          <Button size="xs" variant="default"
            onClick={() => step(act, '能不能跑一个具体的小例子，让我直观看到输入和输出？', '跑个例子看看')}>▶ 跑个例子</Button>
          {phase === 'global' && (
            <Button size="xs" variant="light" color="indigo" onClick={startReading}>🔬 转专注逐行</Button>
          )}
          {phase === 'reading' && (
            <Button size="xs" color="orange" onClick={enterCritique}>🎯 看看它有什么问题</Button>
          )}
          {phase === 'critiquing' && (
            <Button size="xs" variant="default"
              onClick={() => step(act, '够了，给我一句总结：整体风险水平 + 最该先改的一两点', '够了，收尾')}>🏁 收尾</Button>
          )}
        </Group>
      )}

      {!busy && (
        <Group gap="xs" align="flex-end">
          <Textarea
            placeholder="问一个问题 / 追问…" value={q} autosize minRows={1} style={{ flex: 1 }}
            onChange={(e) => setQ(e.currentTarget.value)}
          />
          <Button size="sm" variant="light" disabled={!q.trim()}
            onClick={() => { const t = q.trim(); setQ(''); void step(act, t, '我问：' + t) }}>问</Button>
        </Group>
      )}
    </Stack>
  )
}

function EventLine({ e }: { e: AgentEv }) {
  if (e.kind === 'tool_call')
    return <Text size="xs" style={{ color: '#6c8eff', fontFamily: 'monospace' }}>🔧 {e.tool} {e.input}</Text>
  if (e.kind === 'tool_result')
    return (
      <details style={{ fontSize: 12 }}>
        <summary style={{ color: e.ok ? '#3fb950' : '#f85149', cursor: 'pointer' }}>
          ↳ {e.tool}：{(e.text.split('\n')[0] || '').slice(0, 70)}
        </summary>
        <pre style={{ whiteSpace: 'pre-wrap', maxHeight: 300, overflow: 'auto', margin: '4px 0', color: '#c9d1d9' }}>
          {e.text.slice(0, 15000)}
        </pre>
      </details>
    )
  if (e.kind === 'thought') return <Text size="xs" c="dimmed">💭 {e.text}</Text>
  if (e.kind === 'error') return <Text size="xs" c="red">⚠️ {e.text}</Text>
  return <Text size="xs" c="dimmed">· {e.text}</Text>
}
