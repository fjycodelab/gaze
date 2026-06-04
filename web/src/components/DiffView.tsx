import { useEffect, useState, type ReactNode } from 'react'
import { getShiki, langFromPath, THEME } from '../lib/shiki'
import type { Hunk } from '../types'

/** VSCode 暗色风:Shiki 整段高亮 + 行号 + +/- 色条标识。 */
export default function DiffView({ hunk }: { hunk: Hunk }) {
  const [rows, setRows] = useState<ReactNode[]>([])

  useEffect(() => {
    let alive = true
    void (async () => {
      const hl = await getShiki()
      const lang = langFromPath(hunk.file_path)
      const code = hunk.lines.map((l) => l.text).join('\n')
      let lines: { content: string; color?: string }[][]
      try {
        lines = hl.codeToTokens(code, { lang: lang as never, theme: THEME }).tokens as never
      } catch {
        lines = hunk.lines.map((l) => [{ content: l.text }])
      }
      if (!alive) return
      setRows(
        hunk.lines.map((ln, i) => {
          const toks = lines[i] || [{ content: ln.text }]
          const add = ln.kind === 'add'
          const del = ln.kind === 'del'
          const bg = add ? 'rgba(63,185,80,0.15)' : del ? 'rgba(248,81,73,0.15)' : 'transparent'
          const bar = add ? '#3fb950' : del ? '#f85149' : 'transparent'
          const lno = del ? ln.old : ln.new
          const mark = add ? '+' : del ? '-' : ' '
          return (
            <div key={i} style={{ display: 'flex', background: bg, borderLeft: `3px solid ${bar}`, whiteSpace: 'pre' }}>
              <span style={{ minWidth: '3em', textAlign: 'right', color: '#6e7681', userSelect: 'none', paddingRight: 8 }}>{lno ?? ''}</span>
              <span style={{ minWidth: '1.2em', color: bar === 'transparent' ? '#6e7681' : bar, userSelect: 'none' }}>{mark}</span>
              <span style={{ paddingLeft: 6 }}>
                {toks.map((t, j) => (<span key={j} style={{ color: t.color || '#c9d1d9' }}>{t.content}</span>))}
              </span>
            </div>
          )
        }),
      )
    })()
    return () => { alive = false }
  }, [hunk])

  return (
    <div style={{
      fontFamily: 'JetBrains Mono, Consolas, monospace', fontSize: 12.5, lineHeight: 1.55,
      background: '#0d1117', borderRadius: 8, overflow: 'auto', maxHeight: 360,
      padding: '8px 0', border: '1px solid #30363d',
    }}>
      {rows}
    </div>
  )
}
