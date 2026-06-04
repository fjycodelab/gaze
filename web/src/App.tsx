import { useEffect, useState } from 'react'
import {
  Alert, AppShell, Badge, Button, Card, Collapse, Grid, Group, ScrollArea,
  Stack, Tabs, Text, TextInput, Textarea, Title,
} from '@mantine/core'
import * as api from './api'
import type { AgentEv, Commit, DiffSet, TriageItem } from './types'
import CommitTree from './components/CommitTree'
import HunkList from './components/HunkList'
import DiffView from './components/DiffView'
import StructureGraph from './components/StructureGraph'
import ReadingPanel from './components/ReadingPanel'

export default function App() {
  const [repo, setRepo] = useState('')
  const [ref, setRef] = useState('')
  const [pasteText, setPasteText] = useState('')
  const [showPaste, setShowPaste] = useState(false)

  const [commits, setCommits] = useState<Commit[]>([])
  const [currentCommit, setCurrentCommit] = useState<string | null>(null)
  const [diffset, setDiffset] = useState<DiffSet | null>(null)
  const [items, setItems] = useState<Record<string, TriageItem>>({})
  const [selected, setSelected] = useState<string | null>(null)
  const [struct, setStruct] = useState<{ mermaid: string; note: string } | null>(null)

  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [triageRunning, setTriageRunning] = useState(false)
  const [triageEvents, setTriageEvents] = useState<AgentEv[]>([])
  const [stats, setStats] = useState({ calls: 0, tok_in: 0, tok_out: 0 })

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

  function applyDiffset(ds: DiffSet) {
    setDiffset(ds); setItems({}); setSelected(null); setStruct(null)
  }

  async function guard(fn: () => Promise<void>) {
    setError(''); setBusy(true)
    try { await fn() } catch (e) { setError(String((e as Error).message || e)) } finally { setBusy(false) }
  }

  const doLoadCommits = () => guard(async () => {
    if (!repo.trim()) throw new Error('请填仓库路径')
    const { commits } = await api.loadCommits(repo.trim(), ref)
    setCommits(commits); setCurrentCommit(null)
  })
  const doLoadDiff = () => guard(async () => {
    if (!repo.trim()) throw new Error('请填仓库路径')
    setCurrentCommit(null); applyDiffset(await api.loadDiff(repo.trim(), ref))
  })
  const doPaste = () => guard(async () => {
    if (!pasteText.trim()) throw new Error('粘贴框是空的')
    setCurrentCommit(null); applyDiffset(await api.pasteDiff(pasteText))
  })
  const pickCommit = (hash: string) => guard(async () => {
    setCurrentCommit(hash); applyDiffset(await api.commitDiff(repo.trim(), hash))
  })

  async function runTriage() {
    if (!diffset) return
    setTriageRunning(true); setTriageEvents([])
    const acc: AgentEv[] = []
    await api.runWs({ action: 'triage', diffset_id: diffset.diffset_id }, {
      onEvent: (e) => { acc.push(e); setTriageEvents([...acc]) },
      onTriage: (list) => {
        const m: Record<string, TriageItem> = {}
        list.forEach((it) => { m[it.hunk_id] = it })
        setItems(m)
      },
      onError: (m) => setError(m),
    })
    setTriageRunning(false)
  }

  const selHunk = diffset?.hunks.find((h) => h.id === selected) || null

  return (
    <AppShell header={{ height: 56 }} padding="md">
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between">
          <Group gap="xs">
            <Title order={3} c="indigo.4">gaze</Title>
            <Text size="sm" c="dimmed">看进去 · 陪你一步步读懂每一处改动</Text>
          </Group>
          <Text size="xs" c="dimmed">LLM {stats.calls} calls · in {stats.tok_in} / out {stats.tok_out} tok</Text>
        </Group>
      </AppShell.Header>

      <AppShell.Main>
        <Stack gap="md">
          <Card withBorder padding="sm">
            <Text fw={600} mb={6}>1) 加载 diff</Text>
            <Group align="flex-end">
              <TextInput label="仓库路径" value={repo} onChange={(e) => setRepo(e.currentTarget.value)} style={{ width: 340 }} />
              <TextInput label="ref（留空=工作区 vs HEAD；或 main..HEAD）" value={ref} onChange={(e) => setRef(e.currentTarget.value)} style={{ width: 300 }} />
              <Button variant="light" loading={busy} onClick={doLoadCommits}>📜 加载提交历史</Button>
              <Button loading={busy} onClick={doLoadDiff}>加载当前 diff</Button>
              <Button variant="subtle" onClick={() => setShowPaste((v) => !v)}>粘贴 diff</Button>
            </Group>
            <Collapse in={showPaste}>
              <Group align="flex-end" mt="sm">
                <Textarea placeholder="粘贴 unified diff…" value={pasteText} onChange={(e) => setPasteText(e.currentTarget.value)} autosize minRows={3} style={{ flex: 1, fontFamily: 'monospace' }} />
                <Button variant="light" onClick={doPaste}>解析</Button>
              </Group>
            </Collapse>
            {error && <Alert color="red" mt="sm" title="出错" withCloseButton onClose={() => setError('')}>{error}</Alert>}
          </Card>

          {commits.length > 0 && (
            <Card withBorder padding="sm">
              <Text fw={600} mb={4}>提交历史（点一个节点看它的 diff）</Text>
              <CommitTree commits={commits} current={currentCommit} onPick={pickCommit} />
            </Card>
          )}

          <Grid>
            <Grid.Col span={{ base: 12, md: 4 }}>
              <Card withBorder padding="sm">
                <Group justify="space-between" mb={6}>
                  <Text fw={600}>2) Hunk 列表</Text>
                  <Button size="xs" loading={triageRunning} disabled={!diffset} onClick={runTriage}>⚖ Triage 分诊</Button>
                </Group>
                {diffset && (
                  <Text size="xs" c="dimmed" mb={6}>
                    {diffset.source_desc} · {diffset.n_files} 文件 · {diffset.hunks.length} hunks · +{diffset.total_added}/-{diffset.total_removed}
                  </Text>
                )}
                {diffset
                  ? <HunkList diffset={diffset} items={items} selected={selected} onSelect={setSelected} />
                  : <Text c="dimmed" size="sm">← 先加载 diff（或选一个提交节点）</Text>}
              </Card>
            </Grid.Col>

            <Grid.Col span={{ base: 12, md: 8 }}>
              <Card withBorder padding="sm" mih="60vh">
                {triageRunning ? (
                  <Stack gap={4}>
                    <Text fw={600}>⚖ 正在分诊所有 hunk…</Text>
                    {triageEvents.map((e, i) => <TriageEv key={i} e={e} />)}
                  </Stack>
                ) : selHunk ? (
                  <Stack gap="xs">
                    <Text fw={700}>{selHunk.file_path}</Text>
                    {selHunk.section && <Text size="xs" c="dimmed" style={{ fontFamily: 'monospace' }}>{selHunk.section}</Text>}
                    <Tabs defaultValue="diff" keepMounted={false}>
                      <Tabs.List>
                        <Tabs.Tab value="diff">Diff</Tabs.Tab>
                        <Tabs.Tab value="graph">🕸 关系图</Tabs.Tab>
                      </Tabs.List>
                      <Tabs.Panel value="diff" pt="xs"><DiffView hunk={selHunk} /></Tabs.Panel>
                      <Tabs.Panel value="graph" pt="xs">
                        {struct?.mermaid
                          ? <StructureGraph code={struct.mermaid} />
                          : <Text c="dimmed" size="sm">{struct?.note || '（无结构图）'}</Text>}
                        {struct?.mermaid && struct.note && <Text c="dimmed" size="xs" mt={4}>{struct.note}</Text>}
                      </Tabs.Panel>
                    </Tabs>
                    <ReadingPanel key={selHunk.id} diffset={diffset!} hunk={selHunk} />
                  </Stack>
                ) : (
                  <Text c="dimmed" size="sm">← 选一个 hunk，开始代码领读</Text>
                )}
              </Card>
            </Grid.Col>
          </Grid>
        </Stack>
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
