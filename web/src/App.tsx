import { useEffect, useState } from 'react'
import {
  ActionIcon, AppShell, Badge, Burger, Button, Collapse, Group, ScrollArea,
  SegmentedControl, Stack, Tabs, Text, TextInput, Textarea, Title, Tooltip,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import * as api from './api'
import type { AgentEv, Commit, DiffSet, TriageItem } from './types'
import CommitTree from './components/CommitTree'
import HunkList from './components/HunkList'
import DiffView from './components/DiffView'
import StructureGraph from './components/StructureGraph'
import ReadingPanel from './components/ReadingPanel'
import VSplit from './components/VSplit'
import FileTree from './components/FileTree'

const RISK_COLOR: Record<string, string> = { high: 'red', medium: 'orange', low: 'green' }

type Source =
  | { kind: 'diff'; repo: string; ref: string }
  | { kind: 'commit'; repo: string; hash: string }
  | { kind: 'paste'; text: string }
  | { kind: 'file'; repo: string; path: string }

export default function App() {
  const [navOpened, { toggle: toggleNav }] = useDisclosure(true)
  const [navCollapsed, setNavCollapsed] = useState(false)
  const [loadOpen, setLoadOpen] = useState(true)
  const [mode, setMode] = useState<'diff' | 'files'>('diff')
  const [files, setFiles] = useState<string[]>([])
  const [currentFile, setCurrentFile] = useState<string | null>(null)
  const [overviewActive, setOverviewActive] = useState(false)

  const [repo, setRepo] = useState('')
  const [ref, setRef] = useState('')
  const [pasteText, setPasteText] = useState('')
  const [commits, setCommits] = useState<Commit[]>([])
  const [currentCommit, setCurrentCommit] = useState<string | null>(null)
  const [diffset, setDiffset] = useState<DiffSet | null>(null)
  const [source, setSource] = useState<Source | null>(null)
  const [items, setItems] = useState<Record<string, TriageItem>>({})
  const [selected, setSelected] = useState<string | null>(null)
  const [struct, setStruct] = useState<{ mermaid: string; note: string } | null>(null)
  const [symbols, setSymbols] = useState<Record<string, number>>({})
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [triageRunning, setTriageRunning] = useState(false)
  const [triageEvents, setTriageEvents] = useState<AgentEv[]>([])
  const [stats, setStats] = useState({ calls: 0, tok_in: 0, tok_out: 0, cache_read: 0, cache_creation: 0 })

  useEffect(() => {
    const t = setInterval(() => {
      fetch('/api/stats').then((r) => r.json()).then(setStats).catch(() => {})
    }, 3000)
    return () => clearInterval(t)
  }, [])

  useEffect(() => {
    if (!diffset || !selected) { setStruct(null); return }
    const h = diffset.hunks.find((x) => x.id === selected)
    if (!h || !diffset.repo_path) { setStruct(null); return }
    let alive = true
    api.getStructure(diffset.repo_path, h.file_path, h.new_start, h.new_start + Math.max(h.new_count, 1))
      .then((s) => { if (alive) setStruct(s) })
      .catch(() => { if (alive) setStruct(null) })
    return () => { alive = false }
  }, [selected, diffset])

  useEffect(() => {
    const h = diffset?.hunks.find((x) => x.id === selected)
    if (!diffset || !h || !diffset.repo_path) { setSymbols({}); return }
    let alive = true
    api.getSymbols(diffset.repo_path, h.file_path)
      .then((s) => { if (alive) setSymbols(s.symbols) })
      .catch(() => { if (alive) setSymbols({}) })
    return () => { alive = false }
  }, [selected, diffset])

  function applyDiffset(ds: DiffSet, src: Source) {
    setDiffset(ds); setSource(src); setItems({})
    setSelected(ds.hunks[0]?.id ?? null)  // 自动选第一个,主区立刻有内容
    setStruct(null); setLoadOpen(false)   // 加载后收起加载区,让出空间
    setOverviewActive(false)              // 加载了具体内容 → 退出 overview
  }

  async function guard(fn: () => Promise<void>) {
    setError(''); setBusy(true)
    try { await fn() } catch (e) { setError(String((e as Error).message || e)) } finally { setBusy(false) }
  }
  const doLoadCommits = () => guard(async () => {
    if (!repo.trim()) throw new Error('请填仓库路径')
    setCommits((await api.loadCommits(repo.trim(), ref)).commits); setCurrentCommit(null)
  })
  const doLoadDiff = () => guard(async () => {
    if (!repo.trim()) throw new Error('请填仓库路径')
    setCurrentCommit(null)
    applyDiffset(await api.loadDiff(repo.trim(), ref), { kind: 'diff', repo: repo.trim(), ref })
  })
  const doPaste = () => guard(async () => {
    if (!pasteText.trim()) throw new Error('粘贴框是空的')
    setCurrentCommit(null)
    applyDiffset(await api.pasteDiff(pasteText), { kind: 'paste', text: pasteText })
  })
  const pickCommit = (hash: string) => guard(async () => {
    setCurrentCommit(hash)
    applyDiffset(await api.commitDiff(repo.trim(), hash), { kind: 'commit', repo: repo.trim(), hash })
  })
  const doLoadFileTree = () => guard(async () => {
    if (!repo.trim()) throw new Error('请填仓库路径')
    setFiles((await api.getFileTree(repo.trim())).files)
  })
  const openFile = (path: string) => guard(async () => {
    setCurrentFile(path)
    applyDiffset(await api.openFile(repo.trim(), path), { kind: 'file', repo: repo.trim(), path })
  })

  // 会话过期(后端重启丢了内存 diffset)时,用记住的 source 自动重载。
  async function reloadDiffset(): Promise<DiffSet | null> {
    if (!source) return null
    let ds: DiffSet
    if (source.kind === 'commit') ds = await api.commitDiff(source.repo, source.hash)
    else if (source.kind === 'diff') ds = await api.loadDiff(source.repo, source.ref)
    else if (source.kind === 'paste') ds = await api.pasteDiff(source.text)
    else ds = await api.openFile(source.repo, source.path)
    setDiffset(ds)
    return ds
  }
  async function onExpired() {
    setError('会话已过期（服务可能重启过），已自动重新加载，请再点一次刚才的操作。')
    await reloadDiffset().catch(() => {})
  }

  async function runTriage() {
    if (!diffset) return
    setTriageRunning(true); setTriageEvents([])
    let expired = false
    const acc: AgentEv[] = []
    await api.runWs({ action: 'triage', diffset_id: diffset.diffset_id }, {
      onEvent: (e) => { acc.push(e); setTriageEvents([...acc]) },
      onTriage: (list) => { const m: Record<string, TriageItem> = {}; list.forEach((it) => { m[it.hunk_id] = it }); setItems(m) },
      onError: (m) => { if (m.includes('diffset')) expired = true; else setError(m) },
    })
    if (expired) await onExpired()
    setTriageRunning(false)
  }

  const selHunk = diffset?.hunks.find((h) => h.id === selected) || null
  const selItem = selHunk ? items[selHunk.id] : undefined

  return (
    <AppShell
      header={{ height: 52 }}
      navbar={{ width: 340, breakpoint: 'sm', collapsed: { mobile: !navOpened, desktop: navCollapsed } }}
      padding="md"
    >
      <AppShell.Header>
        <Group h="100%" px="md" gap="sm" wrap="nowrap">
          <Burger opened={navOpened} onClick={toggleNav} hiddenFrom="sm" size="sm" />
          <Tooltip label={navCollapsed ? '展开侧栏' : '收起侧栏'}>
            <ActionIcon variant="subtle" visibleFrom="sm" onClick={() => setNavCollapsed((v) => !v)}>
              {navCollapsed ? '»' : '«'}
            </ActionIcon>
          </Tooltip>
          <Title order={4} c="indigo.4">gaze</Title>
          {diffset && <Text size="xs" c="dimmed" visibleFrom="sm">{diffset.source_desc} · {diffset.hunks.length} hunks</Text>}
          <Group ml="auto" gap="sm" wrap="nowrap">
            {error && <Text size="xs" c="red" lineClamp={1} maw={420}>{error}</Text>}
            <Text size="xs" c="dimmed">
              LLM {stats.calls} · {stats.tok_in}/{stats.tok_out}
              {stats.cache_read ? ` · 缓存命中 ${stats.cache_read}` : ''}
            </Text>
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar p="sm">
        <ScrollArea h="100%" type="hover">
          <Stack gap="sm">
            <SegmentedControl
              fullWidth size="xs" value={mode}
              onChange={(v) => { setMode(v as 'diff' | 'files'); setOverviewActive(false) }}
              data={[{ label: '🔀 Diff Review', value: 'diff' }, { label: '📂 浏览文件', value: 'files' }]}
            />

            {mode === 'diff' ? (
              <>
                <Group justify="space-between">
                  <Text fw={600} size="sm">加载 diff</Text>
                  <Button size="compact-xs" variant="subtle" onClick={() => setLoadOpen((v) => !v)}>{loadOpen ? '收起' : '展开'}</Button>
                </Group>
                <Collapse in={loadOpen}>
                  <Stack gap="xs">
                    <TextInput size="xs" label="仓库路径" value={repo} onChange={(e) => setRepo(e.currentTarget.value)} />
                    <TextInput size="xs" label="ref（留空=工作区；或 main..HEAD）" value={ref} onChange={(e) => setRef(e.currentTarget.value)} />
                    <Group gap="xs" grow>
                      <Button size="xs" variant="light" loading={busy} onClick={doLoadCommits}>📜 提交历史</Button>
                      <Button size="xs" loading={busy} onClick={doLoadDiff}>加载 diff</Button>
                    </Group>
                    <Textarea size="xs" placeholder="或粘贴 unified diff…" value={pasteText} onChange={(e) => setPasteText(e.currentTarget.value)} autosize minRows={2} maxRows={6} styles={{ input: { fontFamily: 'monospace' } }} />
                    <Button size="xs" variant="light" onClick={doPaste}>解析粘贴</Button>
                  </Stack>
                </Collapse>

                {commits.length > 0 && (
                  <>
                    <Text fw={600} size="sm">提交历史</Text>
                    <CommitTree commits={commits} current={currentCommit} onPick={pickCommit} />
                  </>
                )}

                <Group justify="space-between">
                  <Text fw={600} size="sm">Hunks{diffset ? ` (${diffset.hunks.length})` : ''}</Text>
                  <Button size="compact-xs" loading={triageRunning} disabled={!diffset} onClick={runTriage}>⚖ 分诊</Button>
                </Group>
                {diffset
                  ? <HunkList diffset={diffset} items={items} selected={selected} onSelect={setSelected} />
                  : <Text size="xs" c="dimmed">← 先加载 diff</Text>}
              </>
            ) : (
              <>
                <TextInput size="xs" label="仓库路径" value={repo} onChange={(e) => setRepo(e.currentTarget.value)} />
                <Group gap="xs" grow>
                  <Button size="xs" loading={busy} onClick={doLoadFileTree}>📂 加载文件树</Button>
                  <Button size="xs" variant="light" color="grape"
                    onClick={() => { if (repo.trim()) setOverviewActive(true); else setError('请填仓库路径') }}>
                    🧭 从哪开始读
                  </Button>
                </Group>
                {files.length > 0
                  ? <FileTree files={files} selected={currentFile} onPick={openFile} />
                  : <Text size="xs" c="dimmed">点「从哪开始读」让 agent 规划阅读路线；或加载文件树、点文件逐个带读</Text>}
              </>
            )}
          </Stack>
        </ScrollArea>
      </AppShell.Navbar>

      <AppShell.Main>
        {triageRunning ? (
          <Stack gap={4}>
            <Text fw={600}>⚖ 正在分诊所有 hunk…</Text>
            {triageEvents.map((e, i) => <TriageEv key={i} e={e} />)}
          </Stack>
        ) : overviewActive ? (
          <div style={{ height: 'calc(100vh - 52px - 32px)' }}>
            <ReadingPanel key="overview" target={{ kind: 'overview', repo }} onExpired={onExpired} />
          </div>
        ) : selHunk && diffset ? (
          <div style={{ height: 'calc(100vh - 52px - 32px)', display: 'flex', flexDirection: 'column' }}>
            <Group gap="xs" align="center" mb={4} wrap="nowrap">
              <Text fw={700} size="lg" truncate>{selHunk.file_path}</Text>
              {selItem && <Badge color={RISK_COLOR[selItem.risk]} variant="light">{selItem.category}</Badge>}
              <Text size="xs" c="dimmed" style={{ flexShrink: 0 }}>+{selHunk.added}/-{selHunk.removed}</Text>
              {selHunk.section && <Text size="xs" c="dimmed" ff="monospace" truncate>{selHunk.section}</Text>}
            </Group>
            <div style={{ flex: 1, minHeight: 0 }}>
              <VSplit
                initial={340}
                top={
                  <Tabs defaultValue="diff" keepMounted={false}>
                    <Tabs.List>
                      <Tabs.Tab value="diff">Diff</Tabs.Tab>
                      <Tabs.Tab value="graph">🕸 关系图</Tabs.Tab>
                    </Tabs.List>
                    <Tabs.Panel value="diff" pt="xs"><DiffView hunk={selHunk} symbols={symbols} /></Tabs.Panel>
                    <Tabs.Panel value="graph" pt="xs">
                      {struct?.mermaid
                        ? <StructureGraph code={struct.mermaid} />
                        : <Text size="sm" c="dimmed">{struct?.note || '（无结构图）'}</Text>}
                    </Tabs.Panel>
                  </Tabs>
                }
                bottom={<ReadingPanel key={selHunk.id} target={{ kind: 'hunk', repo: diffset.repo_path, diffsetId: diffset.diffset_id, hunkId: selHunk.id }} onExpired={onExpired} />}
              />
            </div>
          </div>
        ) : (
          <Stack align="center" justify="center" h="70vh" gap="xs">
            <Text style={{ fontSize: 40 }}>👁</Text>
            <Text c="dimmed">在左侧加载 diff，选一个 hunk，开始代码领读</Text>
          </Stack>
        )}
      </AppShell.Main>
    </AppShell>
  )
}

function TriageEv({ e }: { e: AgentEv }) {
  if (e.kind === 'tool_call') return <Text size="xs" style={{ color: '#6c8eff', fontFamily: 'monospace' }}>🔧 {e.tool} {e.input}</Text>
  if (e.kind === 'tool_result') return <Text size="xs" c={e.ok ? 'teal' : 'red'}>↳ {(e.text.split('\n')[0] || '').slice(0, 80)}</Text>
  if (e.kind === 'thought') return <Text size="xs" c="dimmed">💭 {e.text.slice(0, 120)}</Text>
  return <Text size="xs" c="dimmed">· {e.text}</Text>
}
