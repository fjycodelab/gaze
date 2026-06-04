import { useEffect, useRef, useState, type ReactNode } from 'react'

/** 垂直分割:上区固定高度(可拖拽手柄调整),下区填充剩余并独立滚动。零依赖。 */
export default function VSplit({
  top, bottom, initial = 320, min = 100,
}: { top: ReactNode; bottom: ReactNode; initial?: number; min?: number }) {
  const [h, setH] = useState(initial)
  const ref = useRef<HTMLDivElement>(null)
  const dragging = useRef(false)

  useEffect(() => {
    function move(e: MouseEvent) {
      if (!dragging.current || !ref.current) return
      const top0 = ref.current.getBoundingClientRect().top
      const max = ref.current.clientHeight - min
      setH(Math.min(Math.max(min, e.clientY - top0), max))
    }
    function up() { dragging.current = false; document.body.style.userSelect = '' }
    window.addEventListener('mousemove', move)
    window.addEventListener('mouseup', up)
    return () => {
      window.removeEventListener('mousemove', move)
      window.removeEventListener('mouseup', up)
    }
  }, [min])

  return (
    <div ref={ref} style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      <div style={{ height: h, overflow: 'auto', flexShrink: 0, paddingRight: 4 }}>{top}</div>
      <div
        onMouseDown={(e) => { dragging.current = true; document.body.style.userSelect = 'none'; e.preventDefault() }}
        title="拖动调整 diff 区高度"
        style={{
          height: 12, cursor: 'row-resize', display: 'flex',
          alignItems: 'center', justifyContent: 'center', flexShrink: 0,
        }}
      >
        <div style={{ width: 48, height: 4, borderRadius: 2, background: 'var(--mantine-color-dark-3)' }} />
      </div>
      <div style={{ flex: 1, minHeight: 0, overflow: 'hidden' }}>{bottom}</div>
    </div>
  )
}
