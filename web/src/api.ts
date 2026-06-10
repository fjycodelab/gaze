import type { AgentEv, Commit, DiffSet, TriageItem } from './types'

async function post<T>(url: string, body: unknown): Promise<T> {
  const r = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!r.ok) {
    const e = await r.json().catch(() => ({ detail: r.statusText }))
    throw new Error(e.detail || '请求失败')
  }
  return r.json()
}

export const loadCommits = (repo: string, ref: string) =>
  post<{ commits: Commit[] }>('/api/load-commits', { repo, ref })
export const commitDiff = (repo: string, hash: string) =>
  post<DiffSet>('/api/commit-diff', { repo, hash })
export const loadDiff = (repo: string, ref: string) =>
  post<DiffSet>('/api/load-diff', { repo, ref })
export const pasteDiff = (text: string) => post<DiffSet>('/api/paste', { text })
export const getStructure = (repo: string, file: string, line_start: number, line_end: number) =>
  post<{ mermaid: string; note: string }>('/api/structure', { repo, file, line_start, line_end })
export const getFileTree = (repo: string) => post<{ files: string[] }>('/api/file-tree', { repo })
export const openFile = (repo: string, path: string) => post<DiffSet>('/api/open-file', { repo, path })
export const getSymbols = (repo: string, path: string) =>
  post<{ symbols: Record<string, number> }>('/api/symbols', { repo, path })
export const getSessionSteps = (repo: string, phase: string, target: string) =>
  post<{ exists: boolean; steps: { role: string; text: string }[]; stale: boolean }>(
    '/api/session-steps', { repo, phase, target })
export const findDef = (repo: string, name: string) =>
  post<{ found: boolean; file?: string; line?: number; code?: string }>(
    '/api/find-def', { repo, name })

export interface WsHandlers {
  onEvent?: (e: AgentEv) => void
  onStep?: (text: string) => void
  onTriage?: (items: TriageItem[]) => void
  onError?: (msg: string) => void
}

/** 开一个 WebSocket 发一条指令,流式接收 agent 事件,done 时关闭并 resolve。 */
export function runWs(payload: Record<string, unknown>, h: WsHandlers): Promise<void> {
  return new Promise((resolve, reject) => {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    const ws = new WebSocket(`${proto}://${location.host}/ws`)
    ws.onopen = () => ws.send(JSON.stringify(payload))
    ws.onmessage = (ev) => {
      const m = JSON.parse(ev.data)
      if (m.type === 'event') h.onEvent?.(m as AgentEv)
      else if (m.type === 'step') h.onStep?.(m.text)
      else if (m.type === 'triage_result') h.onTriage?.(m.items)
      else if (m.type === 'error') h.onError?.(m.message)
      else if (m.type === 'done') {
        ws.close()
        resolve()
      }
    }
    ws.onerror = () => {
      h.onError?.('WebSocket 连接出错')
      reject(new Error('ws error'))
    }
  })
}
