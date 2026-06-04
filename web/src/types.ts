export type LineKind = 'context' | 'add' | 'del'
export type Risk = 'high' | 'medium' | 'low'

export interface DiffLine {
  kind: LineKind
  text: string
  old: number | null
  new: number | null
}

export interface Hunk {
  id: string
  file_path: string
  section: string
  added: number
  removed: number
  new_start: number
  new_count: number
  lines: DiffLine[]
}

export interface DiffSet {
  diffset_id: string
  repo_path: string
  source_desc: string
  total_added: number
  total_removed: number
  n_files: number
  hunks: Hunk[]
}

export interface Commit {
  hash: string
  short: string
  author: string
  date: string
  subject: string
}

export interface TriageItem {
  hunk_id: string
  risk: Risk
  category: string
  reason: string
  mechanical: boolean
}

export interface AgentEv {
  type: 'event'
  kind: string
  text: string
  tool: string
  input: string
  ok: boolean
}
