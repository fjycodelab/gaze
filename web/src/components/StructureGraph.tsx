import { useEffect, useRef, useState } from 'react'
import mermaid from 'mermaid'

mermaid.initialize({ startOnLoad: false, theme: 'dark', securityLevel: 'loose' })

export default function StructureGraph({ code }: { code: string }) {
  const ref = useRef<HTMLDivElement>(null)
  const [err, setErr] = useState('')

  useEffect(() => {
    if (!code) return
    let alive = true
    const id = 'mmd' + Math.random().toString(36).slice(2)
    mermaid
      .render(id, code)
      .then(({ svg }) => { if (alive && ref.current) ref.current.innerHTML = svg })
      .catch(() => { if (alive) setErr('关系图渲染失败') })
    return () => { alive = false }
  }, [code])

  if (err) return <div style={{ color: '#888', fontSize: 13 }}>{err}</div>
  return <div ref={ref} style={{ overflow: 'auto', textAlign: 'center', padding: 8 }} />
}
