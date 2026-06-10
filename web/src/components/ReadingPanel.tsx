import { useEffect, useRef, useState } from 'react'
import {
  Badge, Button, Collapse, Drawer, Group, Loader, Paper, ScrollArea, Stack, Text, Textarea,
} from '@mantine/core'
import ReactMarkdown from 'react-markdown'
import { findDef, getSessionSteps, runWs } from '../api'
import type { AgentEv } from '../types'
import CodeSnippet from './CodeSnippet'

export type Target =
  | { kind: 'hunk'; repo: string; diffsetId: string; hunkId: string }
  | { kind: 'overview'; repo: string }

type Phase = 'idle' | 'flow' | 'global' | 'reading' | 'critiquing' | 'overview'
type Action = 'flow_step' | 'global_step' | 'read_step' | 'critique_step' | 'overview_step'
interface Step { role: 'you' | 'mentor' | 'divider'; text: string }
interface DefView { name: string; found: boolean; file?: string; line?: number; code?: string }

const PHASE_BADGE: Record<Exclude<Phase, 'idle'>, { label: string; color: string }> = {
  flow: { label: '🗺 流程地图', color: 'blue' },
  global: { label: '全局 · 机理导读', color: 'teal' },
  reading: { label: '专注 · 逐行带读', color: 'indigo' },
  critiquing: { label: '专注 · 弊端审视', color: 'orange' },
  overview: { label: '🧭 从哪开始读', color: 'grape' },
}
const PHASE_KEY: Record<Exclude<Phase, 'idle'>, string> = {
  flow: 'flow', global: 'global', reading: 'read', critiquing: 'critique', overview: 'overview',
}
const PHASE_ACTION: Record<Exclude<Phase, 'idle'>, Action> = {
  flow: 'flow_step', global: 'global_step', reading: 'read_step',
  critiquing: 'critique_step', overview: 'overview_step',
}

export default function ReadingPanel({ target, onExpired }: { target: Target; onExpired?: () => void }) {
  const isOverview = target.kind === 'overview'
  const [phase, setPhase] = useState<Phase>(isOverview ? 'overview' : 'idle')
  const [steps, setSteps] = useState<Step[]>([])
  const [events, setEvents] = useState<AgentEv[]>([])
  const [busy, setBusy] = useState(false)
  const [q, setQ] = useState('')
  const [processOpen, setProcessOpen] = useState(true)
  const [defView, setDefView] = useState<DefView | null>(null)
  const [defLoading, setDefLoading] = useState(false)
  const started = useRef(false)

  function basePayload(): Record<string, unknown> {
    return target.kind === 'hunk'
      ? { diffset_id: target.diffsetId, hunk_id: target.hunkId }
      : { repo: target.repo }
  }
  const targetId = () => (target.kind === 'hunk' ? target.hunkId : '')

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

  async function enter(uiPhase: Exclude<Phase, 'idle'>, divider?: string) {
    setPhase(uiPhase)
    setEvents([])
    if (divider) setSteps((s) => [...s, { role: 'divider', text: divider }])
    else setSteps([])
    if (!(await tryRestore(uiPhase))) void step(PHASE_ACTION[uiPhase], '', null, true)
  }

  useEffect(() => {
    if (isOverview && !started.current) {
      started.current = true
      void enter('overview')
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const act: Action = phase === 'idle' ? 'flow_step' : PHASE_ACTION[phase]

  // 点函数名 → 查定义,开抽屉显示实现
  async function openDef(name: string) {
    setDefLoading(true)
    setDefView({ name, found: false })
    const r = await findDef(target.repo, name).catch(() => ({ found: false }))
    setDefView({ name, ...r })
    setDefLoading(false)
  }

  // 抽屉里点「讲解它的流程」→ 同一会话里递归下一层
  function explainFlowOf(name: string) {
    setDefView(null)
    void step(act, `请用同样的流程格式讲解 \`${name}\` 的实现流程`, `🗺 深入 ${name}`)
  }

  if (phase === 'idle') {
    return (
      <Stack gap="sm" h="100%" justify="center" align="center" p="md">
        <Text fw={600}>选一种领读方式</Text>
        <Group>
          <Button color="blue" onClick={() => enter('flow')}>🗺 流程地图（推荐）</Button>
          <Button variant="light" color="teal" onClick={() => enter('global')}>🌍 全局机理</Button>
          <Button variant="light" onClick={() => enter('reading')}>🔬 逐行细读</Button>
        </Group>
        <Text c="dimmed" size="xs" ta="center" maw={560}>
          流程地图：一次给出这段代码的完整执行流程（调用什么→得到什么），**点任意函数名**看实现、再点「讲解流程」逐层下钻 —— 主动权在你。
          全局：从项目地图缩小定位。逐行：一步一停被带着读。上次会话自动恢复。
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
        <Button size="compact-xs" variant="subtle" color="gray"
          onClick={() => { setSteps([]); setEvents([]); void step(act, '', null, true) }}>🔄 重新开始</Button>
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
                    : <MentorMarkdown text={s.text} onChip={openDef} />}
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
          {phase === 'flow' ? (
            <>
              <Text size="xs" c="dimmed">点流程里的函数名可看实现 / 下钻 ·</Text>
              <Button size="xs" variant="default"
                onClick={() => step(act, '这层流程我没太懂，请换个更简单的方式重新讲这一层', '没懂，换种讲法')}>🤔 没懂</Button>
              <Button size="xs" color="orange" onClick={() => enter('critiquing', '—— 进入弊端审视 ——')}>🎯 看看它有什么问题</Button>
            </>
          ) : (
            <>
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
                <Button size="xs" color="orange" onClick={() => enter('critiquing', '—— 进入弊端审视 ——')}>🎯 看看它有什么问题</Button>
              )}
              {phase === 'critiquing' && (
                <Button size="xs" variant="default"
                  onClick={() => step(act, '够了，给我一句总结：整体风险水平 + 最该先改的一两点', '够了，收尾')}>🏁 收尾</Button>
              )}
            </>
          )}
        </Group>
      )}

      {!busy && (
        <Group gap="xs" align="flex-end" style={{ flexShrink: 0 }}>
          <Textarea placeholder={phase === 'flow' ? '问哪个功能 / 函数怎么实现…' : '问一个问题 / 追问…'}
            value={q} autosize minRows={1} maxRows={4} style={{ flex: 1 }}
            onChange={(e) => setQ(e.currentTarget.value)} />
          <Button size="sm" variant="light" disabled={!q.trim()}
            onClick={() => { const t = q.trim(); setQ(''); void step(act, t, '我问：' + t) }}>问</Button>
        </Group>
      )}

      <Drawer opened={defView !== null} onClose={() => setDefView(null)} position="right" size="xl"
        title={defView ? <Group gap="xs"><Text fw={700} ff="monospace">{defView.name}</Text>
          {defView.found && <Text size="xs" c="dimmed">{defView.file}:{defView.line}</Text>}</Group> : null}>
        {defLoading ? (
          <Group gap={6}><Loader size="xs" /><Text size="sm" c="dimmed">查找定义…</Text></Group>
        ) : defView?.found && defView.code ? (
          <Stack gap="sm">
            <CodeSnippet code={defView.code} file={defView.file || ''} startLine={defView.line || 1} />
            <Group>
              <Button size="sm" color="blue" onClick={() => explainFlowOf(defView.name)}>
                🗺 讲解 {defView.name} 的流程（下钻一层）
              </Button>
              <Button size="sm" variant="default" onClick={() => setDefView(null)}>关闭</Button>
            </Group>
          </Stack>
        ) : (
          <Text size="sm" c="dimmed">
            未找到 `{defView?.name}` 的定义 —— 可能是内置函数、第三方库、或动态生成。可以直接在输入框问它。
          </Text>
        )}
      </Drawer>
    </div>
  )
}

/** mentor 消息渲染:行内代码若是标识符 → 可点击 chip(查定义/下钻)。 */
function MentorMarkdown({ text, onChip }: { text: string; onChip: (name: string) => void }) {
  return (
    <div className="md">
      <ReactMarkdown
        components={{
          code: (props) => {
            const { children, className } = props as { children?: unknown; className?: string }
            const txt = String(children ?? '')
            const isBlock = (className || '').includes('language-') || txt.includes('\n')
            const ident = txt.trim().replace(/\(\)$/, '')
            if (!isBlock && /^[A-Za-z_][\w.]*$/.test(ident)) {
              return (
                <code
                  onClick={() => onChip(ident)}
                  title={`查看 ${ident} 的实现`}
                  style={{ cursor: 'pointer', color: '#6c8eff', textDecoration: 'underline dotted', textUnderlineOffset: 3 }}
                >
                  {txt}
                </code>
              )
            }
            return <code className={className}>{txt}</code>
          },
        }}
      >
        {text}
      </ReactMarkdown>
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
