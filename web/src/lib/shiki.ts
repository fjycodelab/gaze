import { createHighlighter, type Highlighter } from 'shiki'

let hl: Highlighter | null = null
let loading: Promise<Highlighter> | null = null

const LANGS = [
  'python', 'javascript', 'typescript', 'tsx', 'jsx', 'json', 'bash',
  'java', 'go', 'rust', 'c', 'cpp', 'markdown', 'yaml', 'html', 'css',
]

export const THEME = 'github-dark'

export async function getShiki(): Promise<Highlighter> {
  if (hl) return hl
  if (!loading) {
    loading = createHighlighter({ themes: [THEME], langs: LANGS }).then((h) => {
      hl = h
      return h
    })
  }
  return loading
}

const EXT_MAP: Record<string, string> = {
  py: 'python', js: 'javascript', ts: 'typescript', tsx: 'tsx', jsx: 'jsx',
  json: 'json', sh: 'bash', java: 'java', go: 'go', rs: 'rust',
  c: 'c', h: 'c', cpp: 'cpp', hpp: 'cpp', md: 'markdown',
  yml: 'yaml', yaml: 'yaml', html: 'html', css: 'css',
}

export function langFromPath(p: string): string {
  const ext = p.split('.').pop()?.toLowerCase() || ''
  return EXT_MAP[ext] || 'text'
}
