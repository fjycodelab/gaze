import { UnstyledButton } from '@mantine/core'

type TreeNode = { [name: string]: TreeNode }

function build(files: string[]): TreeNode {
  const root: TreeNode = {}
  for (const f of files) {
    let node = root
    for (const part of f.split('/')) node = (node[part] ??= {})
  }
  return root
}

export default function FileTree({ files, selected, onPick }: {
  files: string[]
  selected: string | null
  onPick: (path: string) => void
}) {
  return <Node node={build(files)} prefix="" selected={selected} onPick={onPick} />
}

function Node({ node, prefix, selected, onPick }: {
  node: TreeNode
  prefix: string
  selected: string | null
  onPick: (path: string) => void
}) {
  const names = Object.keys(node).sort((a, b) => {
    const ad = Object.keys(node[a]).length > 0
    const bd = Object.keys(node[b]).length > 0
    if (ad !== bd) return ad ? -1 : 1  // 目录优先
    return a.localeCompare(b)
  })
  return (
    <>
      {names.map((name) => {
        const child = node[name]
        const isDir = Object.keys(child).length > 0
        const path = prefix ? `${prefix}/${name}` : name
        if (isDir) {
          return (
            <details key={path} style={{ marginLeft: 10 }} open={prefix === ''}>
              <summary style={{ cursor: 'pointer', fontSize: 13, padding: '2px 0', color: 'var(--mantine-color-dimmed)' }}>
                📁 {name}
              </summary>
              <Node node={child} prefix={path} selected={selected} onPick={onPick} />
            </details>
          )
        }
        return (
          <div key={path} style={{ marginLeft: 10 }}>
            <UnstyledButton
              onClick={() => onPick(path)}
              style={{
                display: 'block', width: '100%', padding: '2px 6px', borderRadius: 4, fontSize: 13,
                background: selected === path ? 'var(--mantine-color-indigo-light)' : undefined,
              }}
            >
              📄 {name}
            </UnstyledButton>
          </div>
        )
      })}
    </>
  )
}
