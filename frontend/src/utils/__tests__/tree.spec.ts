import { describe, expect, it } from 'vitest'

import { buildTree, descendantIds, type TreeSource } from '../tree'

const nodes: TreeSource[] = [
  { id: 'root-b', parent_id: null, name: '被动器件', code: 'PASSIVE', status: 'active', sort_order: 2 },
  { id: 'root-a', parent_id: null, name: '功率器件', code: 'POWER', status: 'active', sort_order: 1 },
  { id: 'child-a2', parent_id: 'root-a', name: 'MOSFET', code: 'MOSFET', status: 'disabled', sort_order: 2 },
  { id: 'child-a1', parent_id: 'root-a', name: '二极管', code: 'DIODE', status: 'active', sort_order: 1 },
  { id: 'grandchild', parent_id: 'child-a1', name: '肖特基', code: 'SCHOTTKY', status: 'active', sort_order: 0 },
  { id: 'orphan', parent_id: 'missing-parent', name: '孤立节点', code: 'ORPHAN', status: 'active', sort_order: 0 },
]

describe('buildTree', () => {
  it('nests children under their parents and sorts by sort_order then name', () => {
    const tree = buildTree(nodes)
    expect(tree.map((node) => node.key)).toEqual(['orphan', 'root-a', 'root-b'])
    const power = tree.find((node) => node.key === 'root-a')
    expect(power?.label).toBe('功率器件（POWER）')
    expect(power?.children?.map((node) => node.key)).toEqual(['child-a1', 'child-a2'])
    expect(power?.disabled).toBe(false)
  })

  it('marks disabled nodes and excluded nodes', () => {
    const tree = buildTree(nodes, { excludedIds: ['root-a', 'child-a1'] })
    const power = tree.find((node) => node.key === 'root-a')
    expect(power?.disabled).toBe(true)
    expect(power?.children?.find((node) => node.key === 'child-a1')?.disabled).toBe(true)
    expect(power?.children?.find((node) => node.key === 'child-a2')?.disabled).toBe(false)
  })

  it('keeps orphan nodes visible at the root', () => {
    const tree = buildTree(nodes)
    expect(tree.find((node) => node.key === 'orphan')?.label).toBe('孤立节点（ORPHAN）')
  })

  it('labels inactive nodes', () => {
    const tree = buildTree(nodes)
    const power = tree.find((node) => node.key === 'root-a')
    const mosfet = power?.children?.find((node) => node.key === 'child-a2')
    expect(mosfet?.label).toBe('MOSFET（MOSFET） · 已停用')
  })

  it('handles an empty list', () => {
    expect(buildTree([])).toEqual([])
  })
})

describe('descendantIds', () => {
  it('lists all descendants without the root', () => {
    const ids = descendantIds(nodes, 'root-a').sort()
    expect(ids).toEqual(['child-a1', 'child-a2', 'grandchild'])
    expect(descendantIds(nodes, 'grandchild')).toEqual([])
    expect(descendantIds(nodes, 'unknown')).toEqual([])
  })
})
