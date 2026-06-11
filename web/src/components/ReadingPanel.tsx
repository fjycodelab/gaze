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

type Phase = 'idle' | 'flow' | 'reading' | 'critiquing' | 'overview'
type Action = 'flow_step' | 'read_step' | 'critique_step' | 'overview_step'
interface Step { role: 'you' | 'mentor' | 'divider'; text: string }
interface Level { title: string; symbol?: string; steps: Step[] }
interface DefView { name: string; found: boolean; file?: string; line?: number; code?: string }

const STALE_DIVIDER: Step = { role: 'divider', text: '⚠️ 代码自上次会话后可能已变化，继续时 agent 会重新核对' }

const PHASE_BADGE: Record<Exclude<Phase, 'idle'>, { label: string; color: string }> = {
  flow: { label: '🗺 流程地图', color: 'blue' },
  reading: { label: '🔬 逐行细读', color: 'indigo' },
  critiquing: { label: '🎯 弊端审视', color: 'orange' },
  overview: { label: '🧭 功能地图', color: 'grape' },
}
const PHASE_KEY: Record<Exclude<Phase, 'idle'>, string> = {
  flow: 'flow', reading: 'read', critiquing: 'critique', overview: 'overview',
}
const PHASE_ACTION: Record<Exclude<Phase, 'idle'>, Action> = {
  flow: 'flow_step', reading: 'read_step', critiquing: 'critique_step', overview: 'overview_step',
}

export default function ReadingPanel({ target, onExpired }: { target: Target; onExpired?: () => void }) {
  const isOverview = target.kind === 'overview'
  const [phase, setPhase] = useState<Phase>(isOverview ? 'overview' : 'idle')
  const [steps, setSteps] = useState<Step[]>([])           // 非 flow 档的线性对话
  const [levels, setLevels] = useState<Level[]>([])        // flow 档的层级栈
  const [cur, setCur] = useState(0)
  const [events, setEvents] = useState<AgentEv[]>([])
  const [busy, setBusy] = useState(false)
  const [q, setQ] = useState('')
  const [processOpen, setProcessOpen] = useState(true)
  const [defView, setDefView] = useState<DefView | null>(null)
  const [defLoading, setDefLoading] = useState(false)
  const started = useRef(false)

  function basePayload(): Record<string, unknown> {
    const repo = { repo: target.repo }
    return target.kind === 'hunk'
      ? { ...repo, diffset_id: target.diffsetId, hunk_id: target.hunkId }
      : repo
  }
  const targetId = () => (target.kind === 'hunk' ? target.hunkId : '')
  // 下钻栈(面包屑符号序列)存 localStorage,重进同一目标时恢复;各层对话由各自符号会话从后端恢复
  const stackKey = () => `gaze-flow-stack:${target.repo}|${targetId()}`
  function saveStack(symbols: string[]) {
    try { localStorage.setItem(stackKey(), JSON.stringify(symbols)) } catch { /* 满/禁用则忽略 */ }
  }

  function appendLevel(idx: number, st: Step) {
    setLevels((ls) => ls.map((lv, i) => (i === idx ? { ...lv, steps: [...lv.steps, st] } : lv)))
  }

  async function runOnce(payload: Record<string, unknown>, onMentor: (t: string) => void) {
    setBusy(true)
    setEvents([])
    const acc: AgentEv[] = []
    try {
      await runWs(payload, {
        onEvent: (e) => { acc.push(e); setEvents([...acc]) },
        onStep: onMentor,
        onError: (m) => {
          if (m.includes('diffset')) {
            onExpired?.()
            onMentor('⚠️ 会话已过期（服务可能重启），已自动重载，请再点一次刚才的按钮。')
          } else onMentor('⚠️ ' + m)
        },
      })
    } catch { /* onError 已反馈 */ } finally { setBusy(false) }
  }

  // ---- 非 flow 档(线性) ----
  async function step(action: Action, userMsg: string, display: string | null, restart = false) {
    if (busy) return
    if (display) setSteps((s) => [...s, { role: 'you', text: display }])
    await runOnce(
      { action, ...basePayload(), user_msg: userMsg, display: display ?? '', restart },
      (t) => setSteps((s) => [...s, { role: 'mentor', text: t }]),
    )
  }

  async function tryRestoreLinear(uiPhase: Exclude<Phase, 'idle' | 'flow'>): Promise<boolean> {
    const r = await getSessionSteps(target.repo, PHASE_KEY[uiPhase], targetId()).catch(() => null)
    if (r?.exists && r.steps.length) {
      const restored = r.steps as Step[]
      setSteps(r.stale ? [...restored, STALE_DIVIDER] : restored)
      return true
    }
    return false
  }

  async function enterLinear(uiPhase: Exclude<Phase, 'idle' | 'flow'>, divider?: string) {
    setPhase(uiPhase)
    setEvents([])
    if (divider) setSteps((s) => [...s, { role: 'divider', text: divider }])
    else setSteps([])
    if (!(await tryRestoreLinear(uiPhase))) void step(PHASE_ACTION[uiPhase], '', null, true)
  }

  // ---- flow 档(层级栈) ----
  async function flowStep(idx: number, symbol: string | undefined, userMsg: string,
                          display: string | null, restart = false) {
    if (busy) return
    if (display) appendLevel(idx, { role: 'you', text: display })
    await runOnce(
      { action: 'flow_step', ...basePayload(), ...(symbol ? { symbol } : {}),
        user_msg: userMsg, display: display ?? '', restart },
      (t) => appendLevel(idx, { role: 'mentor', text: t }),
    )
  }

  async function enterFlow() {
    setPhase('flow')
    setEvents([])
    const r = await getSessionSteps(target.repo, 'flow', targetId()).catch(() => null)
    const rootSteps: Step[] = (r?.exists && r.steps.length)
      ? (r.stale ? [...(r.steps as Step[]), STALE_DIVIDER] : (r.steps as Step[]))
      : []
    let stack: string[] = []
    try { stack = JSON.parse(localStorage.getItem(stackKey()) || '[]') } catch { stack = [] }
    const lvls: Level[] = [
      { title: '流程地图', steps: rootSteps },
      ...stack.map((n) => ({ title: n, symbol: n, steps: [] as Step[] })),
    ]
    setLevels(lvls)
    setCur(lvls.length - 1)
    if (!rootSteps.length) void flowStep(0, undefined, '', null, true)
    // 逐层从后端恢复各符号会话的对话
    stack.forEach((n, j) => {
      void getSessionSteps(target.repo, 'flow', 'sym:' + n)
        .then((rr) => {
          if (rr?.exists && rr.steps.length) {
            const st = rr.stale ? [...(rr.steps as Step[]), STALE_DIVIDER] : (rr.steps as Step[])
            setLevels((ls) => ls.map((lv, i) => (i === j + 1 ? { ...lv, steps: st } : lv)))
          }
        })
        .catch(() => {})
    })
  }

  async function pushSymbol(name: string) {
    setDefView(null)
    if (phase !== 'flow') {  // 其他档里点「下钻」→ 线性追问
      const p = (phase === 'idle' ? 'reading' : phase) as Exclude<Phase, 'idle' | 'flow'>
      void step(PHASE_ACTION[p], `请讲解 \`${name}\` 的实现流程`, `深入 ${name}`)
      return
    }
    const idx = cur + 1
    const baseSyms = levels.slice(1, cur + 1).map((l) => l.symbol).filter(Boolean) as string[]
    saveStack([...baseSyms, name])
    setLevels((ls) => [...ls.slice(0, cur + 1), { title: name, symbol: name, steps: [] }])
    setCur(idx)
    const r = await getSessionSteps(target.repo, 'flow', 'sym:' + name).catch(() => null)
    if (r?.exists && r.steps.length) {
      const restored = r.steps as Step[]
      setLevels((ls) => ls.map((lv, i) =>
        i === idx ? { ...lv, steps: r.stale ? [...restored, STALE_DIVIDER] : restored } : lv))
    } else void flowStep(idx, name, '', null, true)
  }

  useEffect(() => {
    if (isOverview && !started.current) {
      started.current = true
      void enterLinear('overview')
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // 点函数名 → 查定义抽屉
  async function openDef(name: string) {
    setDefLoading(true)
    setDefView({ name, found: false })
    const r = await findDef(target.repo, name).catch(() => ({ found: false }))
    setDefView({ name, ...r })
    setDefLoading(false)
  }

  if (phase === 'idle') {
    return (
      <Stack gap="sm" h="100%" justify="center" align="center" p="md">
        <Text fw={600}>选一种领读方式</Text>
        <Group>
          <Button color="blue" onClick={() => enterFlow()}>🗺 流程地图（推荐）</Button>
          <Button variant="light" onClick={() => enterLinear('reading')}>🔬 逐行细读</Button>
        </Group>
        <Text c="dimmed" size="xs" ta="center" maw={560}>
          流程地图：一次给出完整执行流程，点任意函数名看实现、逐层下钻（面包屑随时回上层）。
          逐行细读：适合没有调用关系的稠密算法（循环/索引/状态机），一步一停陪你抠细节。
        </Text>
      </Stack>
    )
  }

  const badge = PHASE_BADGE[phase]
  const transcript: Step[] = phase === 'flow' ? (levels[cur]?.steps ?? []) : steps
  const curSymbol = phase === 'flow' ? levels[cur]?.symbol : undefined

  function sendInput() {
    const t = q.trim()
    if (!t || phase === 'idle') return
    setQ('')
    if (phase === 'flow') void flowStep(cur, curSymbol, t, '我问：' + t)
    else void step(PHASE_ACTION[phase], t, '我问：' + t)
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', gap: 8 }}>
      <Group gap="xs" style={{ flexShrink: 0 }} wrap="wrap">
        <Badge variant="light" color={badge.color} size="lg">{badge.label}</Badge>
        {!isOverview && (
          <Button size="compact-xs" variant="subtle" color="gray"
            onClick={() => { setPhase('idle'); setSteps([]); setLevels([]); setEvents([]) }}>↩ 换档</Button>
        )}
        <Button size="compact-xs" variant="subtle" color="gray" onClick={() => {
          if (phase === 'flow') {
            setLevels((ls) => ls.map((lv, i) => (i === cur ? { ...lv, steps: [] } : lv)))
            void flowStep(cur, curSymbol, '', null, true)
          } else { setSteps([]); void step(PHASE_ACTION[phase], '', null, true) }
        }}>🔄 重新开始</Button>
      </Group>

      {phase === 'flow' && levels.length > 0 && (
        <Group gap={2} style={{ flexShrink: 0 }} wrap="wrap">
          {levels.map((lv, i) => (
            <Group gap={2} key={i} wrap="nowrap">
              {i > 0 && <Text size="xs" c="dimmed">›</Text>}
              <Button size="compact-xs" variant={i === cur ? 'light' : 'subtle'}
                color={i === cur ? 'blue' : 'gray'} ff={lv.symbol ? 'monospace' : undefined}
                onClick={() => {
                  setCur(i)
                  setLevels((ls) => ls.slice(0, i + 1))
                  saveStack(levels.slice(1, i + 1).map((l) => l.symbol).filter(Boolean) as string[])
                }}>
                {lv.title}
              </Button>
            </Group>
          ))}
        </Group>
      )}

      <ScrollArea style={{ flex: 1, minHeight: 0 }} type="auto">
        <Stack gap={8} p="xs" style={{ background: 'var(--mantine-color-dark-8)', borderRadius: 8 }}>
          {transcript.map((s, i) =>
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
          {busy && transcript[transcript.length - 1]?.role !== 'mentor' && (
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
        <Group gap="xs" style={{ flexShrink: 0 }} wrap="wrap">
          {phase === 'flow' && (
            <>
              <Text size="xs" c="dimmed">点函数名看实现/下钻 · 面包屑回上层 ·</Text>
              <Button size="xs" variant="default"
                onClick={() => flowStep(cur, curSymbol, '这层流程我没太懂，请换个更简单的方式重新讲这一层', '没懂，换种讲法')}>🤔 没懂</Button>
              {!isOverview && (
                <Button size="xs" color="orange" onClick={() => enterLinear('critiquing', '—— 进入弊端审视 ——')}>🎯 有什么问题</Button>
              )}
            </>
          )}
          {phase === 'reading' && (
            <>
              <Button size="xs" onClick={() => step('read_step', '继续', '懂了，继续')}>✅ 懂了，继续</Button>
              <Button size="xs" variant="default"
                onClick={() => step('read_step', '这步我没太懂，请换个更简单的角度或打个比方再讲一遍', '没懂，换种讲法')}>🤔 没懂</Button>
              <Button size="xs" variant="default"
                onClick={() => step('read_step', '能不能跑一个具体的小例子，让我直观看到输入和输出？', '跑个例子看看')}>▶ 跑个例子</Button>
              <Button size="xs" color="orange" onClick={() => enterLinear('critiquing', '—— 进入弊端审视 ——')}>🎯 有什么问题</Button>
            </>
          )}
          {phase === 'critiquing' && (
            <Text size="xs" c="dimmed">输入「细说 N」展开那条 · 「证明 N」沙箱实证 · 点函数名看实现</Text>
          )}
          {phase === 'overview' && (
            <Text size="xs" c="dimmed">点功能入口的函数名看实现 · 或直接说「读 X 功能」</Text>
          )}
        </Group>
      )}

      {!busy && (
        <Group gap="xs" align="flex-end" style={{ flexShrink: 0 }}>
          <Textarea
            placeholder={
              phase === 'flow' ? '问这一层的任何问题 / 问某个函数…'
              : phase === 'critiquing' ? '细说 N / 证明 N / 追问…'
              : phase === 'overview' ? '读 X 功能 / 问任何问题…' : '问一个问题 / 追问…'}
            value={q} autosize minRows={1} maxRows={4} style={{ flex: 1 }}
            onChange={(e) => setQ(e.currentTarget.value)} />
          <Button size="sm" variant="light" disabled={!q.trim()} onClick={sendInput}>问</Button>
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
              <Button size="sm" color="blue" onClick={() => pushSymbol(defView.name)}>
                🗺 下钻：讲解 {defView.name}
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
                <code onClick={() => onChip(ident)} title={`查看 ${ident} 的实现`}
                  style={{ cursor: 'pointer', color: '#6c8eff', textDecoration: 'underline dotted', textUnderlineOffset: 3 }}>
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
