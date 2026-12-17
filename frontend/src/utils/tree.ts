/** Tree helpers for categories and locations (flat list -> NTreeSelect options). */

export interface TreeSource {
  id: string
  parent_id: string | null
  name: string
  code?: string
  status: string
  sort_order: number
}

export interface TreeSelectOption {
  [key: string]: unknown
  key: string
  label: string
  disabled?: boolean
  children?: TreeSelectOption[]
}

function compareNodes(a: TreeSource, b: TreeSource): number {
  return (
    a.sort_order - b.sort_order ||
    a.name.localeCompare(b.name, 'zh-CN') ||
    a.id.localeCompare(b.id)
  )
}

function nodeLabel(node: TreeSource): string {
  const basis = node.code ? `${node.name}（${node.code}）` : node.name
  return node.status === 'active' ? basis : `${basis} · 已停用`
}

/**
 * Build nested options. Nodes whose parent is missing from the list are shown
 * at the root so data is never silently hidden. `excludedIds` marks nodes as
 * disabled (used to prevent selecting a category/location as its own parent).
 */
export function buildTree(
  items: TreeSource[],
  options: { excludedIds?: Iterable<string> } = {},
): TreeSelectOption[] {
  const excluded = new Set(options.excludedIds ?? [])
  const knownIds = new Set(items.map((item) => item.id))
  const childrenByParent = new Map<string, TreeSource[]>()
  for (const item of items) {
    if (item.parent_id === null || !knownIds.has(item.parent_id)) continue
    const list = childrenByParent.get(item.parent_id) ?? []
    list.push(item)
    childrenByParent.set(item.parent_id, list)
  }
  for (const list of childrenByParent.values()) list.sort(compareNodes)

  const build = (node: TreeSource): TreeSelectOption => {
    const children = (childrenByParent.get(node.id) ?? []).map(build)
    return {
      key: node.id,
      label: nodeLabel(node),
      disabled: excluded.has(node.id),
      ...(children.length ? { children } : {}),
    }
  }

  return items
    .filter((item) => item.parent_id === null || !knownIds.has(item.parent_id))
    .sort(compareNodes)
    .map(build)
}

export function descendantIds(items: TreeSource[], id: string): string[] {
  const childrenByParent = new Map<string, string[]>()
  for (const item of items) {
    if (!item.parent_id) continue
    const list = childrenByParent.get(item.parent_id) ?? []
    list.push(item.id)
    childrenByParent.set(item.parent_id, list)
  }
  const result: string[] = []
  const queue = [...(childrenByParent.get(id) ?? [])]
  while (queue.length) {
    const current = queue.shift() as string
    result.push(current)
    queue.push(...(childrenByParent.get(current) ?? []))
  }
  return result
}
