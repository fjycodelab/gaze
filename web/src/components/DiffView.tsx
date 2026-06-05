import { useEffect, useRef, useState } from 'react'
import { getShiki, langFromPath, THEME } from '../lib/shiki'
import type { Hunk } from '../types'

type Tok = { content: string; color?: string }

/** VSCode 暗色风:Shiki 高亮 + 行号 + +/- 色条;已知函数/类名可点击跳到定义(同文件)。 */
export default function DiffView({ hunk, symbols }: { hunk: Hunk; symbols?: Record<string, number> }) {
  const [tokens, setTokens] = useState<Tok[][] | null>(null)
  const [flash, setFlash] = useState<number | null>(null)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let alive = true
    void (async () => {
      const hl = await getShiki()
      const code = hunk.lines.map((l) => l.text).join('\n')
      let toks: Tok[][]
      try {
        toks = hl.codeToTokens(code, { lang: langFromPath(hunk.file_path) as never, theme: THEME }).tokens as never
      } catch {
        toks = hunk.lines.map((l) => [{ content: l.text }])
      }
      if (alive) setTokens(toks)
    })()
    return () => { alive = false }
  }, [hunk])

  function jumpTo(line: number) {
    const el = ref.current?.querySelector(`[data-line="${line}"]`)
    if (el) {
      el.scrollIntoView({ block: 'center', behavior: 'smooth' })
      setFlash(line)
      window.setTimeout(() => setFlash(null), 1300)
    }
  }

  return (
    <div
      ref={ref}
      style={{
        fontFamily: 'JetBrains Mono, Consolas, monospace', fontSize: 12.5, lineHeight: 1.55,
        background: '#0d1117', borderRadius: 8, overflow: 'auto',
        padding: '8px 0', border: '1px solid #30363d',
      }}
    >
      {tokens === null && <div style={{ padding: 8, color: '#888' }}>加载高亮…</div>}
      {hunk.lines.map((ln, i) => {
        const toks = (tokens && tokens[i]) || [{ content: ln.text }]
        const add = ln.kind === 'add'
        const del = ln.kind === 'del'
        const lno = del ? ln.old : ln.new
        const bar = add ? '#3fb950' : del ? '#f85149' : 'transparent'
        const mark = add ? '+' : del ? '-' : ' '
        const flashing = flash !== null && ln.new === flash
        const bg = flashing
          ? 'rgba(255,212,59,0.35)'
          : add ? 'rgba(63,185,80,0.15)' : del ? 'rgba(248,81,73,0.15)' : 'transparent'
        return (
          <div
            key={i} data-line={ln.new ?? ''}
            style={{ display: 'flex', background: bg, borderLeft: `3px solid ${bar}`, whiteSpace: 'pre', transition: 'background 0.4s' }}
          >
            <span style={{ minWidth: '3em', textAlign: 'right', color: '#6e7681', userSelect: 'none', paddingRight: 8 }}>{lno ?? ''}</span>
            <span style={{ minWidth: '1.2em', color: bar === 'transparent' ? '#6e7681' : bar, userSelect: 'none' }}>{mark}</span>
            <span style={{ paddingLeft: 6 }}>
              {toks.map((t, j) => {
                const defLine = symbols ? symbols[t.content] : undefined
                if (defLine !== undefined) {
                  return (
                    <span
                      key={j}
                      onClick={() => jumpTo(defLine)}
                      title={`跳到 ${t.content} 的定义（第 ${defLine} 行）`}
                      style={{
                        color: t.color || '#c9d1d9', cursor: 'pointer',
                        textDecoration: 'underline', textDecorationStyle: 'dotted', textUnderlineOffset: 2,
                      }}
                    >
                      {t.content}
                    </span>
                  )
                }
                return <span key={j} style={{ color: t.color || '#c9d1d9' }}>{t.content}</span>
              })}
            </span>
          </div>
        )
      })}
    </div>
  )
}
