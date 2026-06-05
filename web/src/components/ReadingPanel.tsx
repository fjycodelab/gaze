import { useEffect, useRef, useState } from 'react'
import {
  Badge, Button, Collapse, Group, Loader, Paper, ScrollArea, Stack, Text, Textarea,
} from '@mantine/core'
import ReactMarkdown from 'react-markdown'
import { getSessionSteps, runWs } from '../api'
import type { AgentEv } from '../types'

export type Target =
  | { kind: 'hunk'; repo: string; diffsetId: string; hunkId: string }
  | { kind: 'overview'; repo: string }

type Phase = 'idle' | 'global' | 'reading' | 'critiquing' | 'overview'
type Action = 'global_step' | 'read_step' | 'critique_step' | 'overview_step'
interface Step { role: 'you' | 'mentor' | 'divider'; text: string }

const PHASE_BADGE: Record<Exclude<Phase, 'idle'>, { label: string; color: string }> = {
  global: { label: '全局 · 机理导读', color: 'teal' },
  reading: { label: '专注 · 逐行带读', color: 'indigo' },
  critiquing: { label: '专注 · 弊端审视', color: 'orange' },
  overview: { label: '🧭 从哪开始读', color: 'grape' },
}
// 前端 UI phase → 后端持久化 phase（与 store key 一致）
const PHASE_KEY: Record<Exclude<Phase, 'idle'>, string> = {
  global: 'global', reading: 'read', critiquing: 'critique', overview: 'overview',
}

export default function ReadingPanel({ target, onExpired }: { target: Target; onExpired?: () => void }) {
  const isOverview = target.kind === 'overview'
  const [phase, setPhase] = useState<Phase>(isOverview ? 'overview' : 'idle')
  const [steps, setSteps] = useState<Step[]>([])
  const [events, setEvents] = useState<AgentEv[]>([])
  const [busy, setBusy] = useState(false)
  const [q, setQ] = useState('')
  const [processOpen, setProcessOpen] = useState(true)
  const started = useRef(false)

  function basePayload(): Record<string, unknown> {
    return target.kind === 'hunk'
      ? { diffset_id: target.diffsetId, hunk_id: target.hunkId }
      : { repo: target.repo }
  }
  function targetId(): string {
    return target.kind === 'hunk' ? target.hunkId : ''
  }

  async function step(action: Action, userMsg: string, display: string | null, restart = false) {
    if (busy) return
    setBusy(true)
    if (display) setSteps((s) => [...s, { role: 'you', text: display }])
    setEvents([])
    const acc: AgentEv[] = []
    try {
      await runWs(
        { action, ...basePayload(), user_msg: userMsg, display: display ?? '', restart },
        {
          onEvent: (e) => { acc.push(e); setEvents([...acc]) },
          onStep: (t) => setSteps((s) => [...s, { role: 'mentor', text: t }]),
          onError: (m) => {
            if (m.includes('diffset')) {
              onExpired?.()
              setSteps((s) => [...s, { role: 'mentor', text: '⚠️ 会话已过期（服务可能重启），已自动重载，请再点一次刚才的按钮。' }])
            } else {
              setSteps((s) => [...s, { role: 'mentor', text: '⚠️ ' + m }])
            }
          },
        },
      )
    } catch {
      /* onError 已反馈 */
    } finally {
      setBusy(false)
    }
  }

  /** 进某档前先查存档:有历史就恢复显示(陈旧则提示)，返回是否已恢复。 */
  async function tryRestore(uiPhase: Exclude<Phase, 'idle'>): Promise<boolean> {
    const r = await getSessionSteps(target.repo, PHASE_KEY[uiPhase], targetId()).catch(() => null)
    if (r?.exists && r.steps.length) {
      const restored = r.steps as Step[]
      setSteps(r.stale
        ? [...restored, { role: 'divider', text: '⚠️ 代码自上次会话后可能已变化，继续时 agent 会重新核对' }]
        : restored)
      return true
    }
    return false
  }

  async function enter(uiPhase: Exclude<Phase, 'idle'>, action: Action, divider?: string) {
    setPhase(uiPhase)
    setEvents([])
    if (divider) setSteps((s) => [...s, { role: 'divider', text: divider }])
    else setSteps([])
    if (!(await tryRestore(uiPhase))) void step(action, '', null, true)
  }

  // overview：挂载即恢复或开讲（StrictMode 下用 ref 防重复）
  useEffect(() => {
    if (isOverview && !started.current) {
      started.current = true
      void enter('overview', 'overview_step')
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const act: Action = isOverview
    ? 'overview_step'
    : phase === 'critiquing' ? 'critique_step' : phase === 'global' ? 'global_step' : 'read_step'

  const startGlobal = () => void enter('global', 'global_step')
  const startReading = () => void enter('reading', 'read_step')
  const enterCritique = () => void enter('critiquing', 'critique_step', '—— 进入弊端审视 ——')
  const doRestart = () => { setSteps([]); setEvents([]); void step(act, '', null, true) }

  if (phase === 'idle') {
    return (
      <Stack gap="sm" h="100%" justify="center" align="center" p="md">
        <Text fw={600}>选一种领读方式</Text>
        <Group>
          <Button variant="light" color="teal" onClick={startGlobal}>🌍 全局机理导读</Button>
          <Button onClick={startReading}>🔬 专注逐行细读</Button>
        </Group>
        <Text c="dimmed" size="xs" ta="center" maw={520}>
          全局：先搞懂这个文件 / 模块整体怎么运作。专注：逐段逐行读，读懂后还能看弊端。
          上次读到一半的会话会自动恢复。
        </Text>
      </Stack>
    )
  }

  const badge = PHASE_BADGE[phase]

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', gap: 8 }}>
      <Group gap="xs" style={{ flexShrink: 0 }}>
        <Badge variant="light" color={badge.color} size="lg">{badge.label}</Badge>
        {!isOverview && (
          <Button size="compact-xs" variant="subtle" color="gray"
            onClick={() => { setPhase('idle'); setSteps([]); setEvents([]) }}>↩ 换档</Button>
        )}
        <Button size="compact-xs" variant="subtle" color="gray" onClick={doRestart}>🔄 重新开始</Button>
      </Group>

      <ScrollArea style={{ flex: 1, minHeight: 0 }} type="auto">
        <Stack gap={8} p="xs" style={{ background: 'var(--mantine-color-dark-8)', borderRadius: 8 }}>
          {steps.map((s, i) =>
            s.role === 'divider' ? (
              <Text key={i} ta="center" size="xs" c="dimmed">{s.text}</Text>
            ) : (
              <Group key={i} justify={s.role === 'you' ? 'flex-end' : 'flex-start'}>
                <Paper p="xs" radius="lg" shadow="xs" withBorder={s.role === 'mentor'}
                  style={{ maxWidth: '88%', background: s.role === 'you' ? 'var(--mantine-color-indigo-6)' : 'var(--mantine-color-dark-6)' }}>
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
      </ScrollArea>

      {events.length > 0 && (
        <Paper withBorder p="xs" radius="md" style={{ background: 'var(--mantine-color-dark-8)', flexShrink: 0 }}>
          <Group justify="space-between" gap={4} style={{ cursor: 'pointer' }} onClick={() => setProcessOpen((o) => !o)}>
            <Text size="xs" c="dimmed">领读过程（它读了什么 / 跑了什么）</Text>
            <Text size="xs" c="dimmed">{processOpen ? '▾ 收起' : `▸ 展开 (${events.length})`}</Text>
          </Group>
          <Collapse in={processOpen}>
            <Stack gap={2} mt={4} style={{ maxHeight: 160, overflow: 'auto' }}>
              {events.map((e, i) => <EventLine key={i} e={e} />)}
            </Stack>
          </Collapse>
        </Paper>
      )}

      {!busy && (
        <Group gap="xs" style={{ flexShrink: 0 }}>
          <Button size="xs" onClick={() => step(act, '继续', isOverview ? '下一站' : '懂了，继续')}>
            {isOverview ? '➡ 下一站' : '✅ 懂了，继续'}
          </Button>
          <Button size="xs" variant="default"
            onClick={() => step(act, '这步我没太懂，请换个更简单的角度或打个比方再讲一遍', '没懂，换种讲法')}>🤔 没懂</Button>
          {!isOverview && (
            <Button size="xs" variant="default"
              onClick={() => step(act, '能不能跑一个具体的小例子，让我直观看到输入和输出？', '跑个例子看看')}>▶ 跑个例子</Button>
          )}
          {(phase === 'global' || phase === 'reading') && (
            <Button size="xs" color="orange" onClick={enterCritique}>🎯 看看它有什么问题</Button>
          )}
          {phase === 'critiquing' && (
            <Button size="xs" variant="default"
              onClick={() => step(act, '够了，给我一句总结：整体风险水平 + 最该先改的一两点', '够了，收尾')}>🏁 收尾</Button>
          )}
        </Group>
      )}

      {!busy && (
        <Group gap="xs" align="flex-end" style={{ flexShrink: 0 }}>
          <Textarea placeholder="问一个问题 / 追问…" value={q} autosize minRows={1} maxRows={4} style={{ flex: 1 }}
            onChange={(e) => setQ(e.currentTarget.value)} />
          <Button size="sm" variant="light" disabled={!q.trim()}
            onClick={() => { const t = q.trim(); setQ(''); void step(act, t, '我问：' + t) }}>问</Button>
        </Group>
      )}
    </div>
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
