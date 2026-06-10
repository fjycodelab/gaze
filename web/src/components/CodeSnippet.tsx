import { useEffect, useState, type ReactNode } from 'react'
import { getShiki, langFromPath, THEME } from '../lib/shiki'

/** 抽屉里显示函数实现:Shiki 高亮 + 从真实行号起的行号列。 */
export default function CodeSnippet({ code, file, startLine }: {
  code: string
  file: string
  startLine: number
}) {
  const [rows, setRows] = useState<ReactNode[] | null>(null)

  useEffect(() => {
    let alive = true
    void (async () => {
      const hl = await getShiki()
      const srcLines = code.split('\n')
      let tokens: { content: string; color?: string }[][]
      try {
        tokens = hl.codeToTokens(code, { lang: langFromPath(file) as never, theme: THEME }).tokens as never
      } catch {
        tokens = srcLines.map((l) => [{ content: l }])
      }
      if (!alive) return
      setRows(srcLines.map((_, i) => (
        <div key={i} style={{ display: 'flex', whiteSpace: 'pre' }}>
          <span style={{ minWidth: '3.5em', textAlign: 'right', color: '#6e7681', userSelect: 'none', paddingRight: 10 }}>
            {startLine + i}
          </span>
          <span>
            {(tokens[i] || [{ content: srcLines[i] }]).map((t, j) => (
              <span key={j} style={{ color: t.color || '#c9d1d9' }}>{t.content}</span>
            ))}
          </span>
        </div>
      )))
    })()
    return () => { alive = false }
  }, [code, file, startLine])

  return (
    <div style={{
      fontFamily: 'JetBrains Mono, Consolas, monospace', fontSize: 12.5, lineHeight: 1.55,
      background: '#0d1117', borderRadius: 8, overflow: 'auto', maxHeight: '70vh',
      padding: '8px 4px', border: '1px solid #30363d',
    }}>
      {rows ?? <div style={{ padding: 8, color: '#888' }}>加载高亮…</div>}
    </div>
  )
}
