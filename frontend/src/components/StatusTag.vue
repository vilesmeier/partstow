<script setup lang="ts">
import { computed } from 'vue'
import { NTag } from 'naive-ui'

import { movementTypeLabel, movementTypeTagType, type TagType } from '@/utils/format'

type Entry = { label: string; type: TagType }

const MAPS: Record<string, Record<string, Entry>> = {
  part: {
    active: { label: '启用', type: 'success' },
    inactive: { label: '停用', type: 'warning' },
    archived: { label: '已归档', type: 'default' },
  },
  stock: {
    in_stock: { label: '库存充足', type: 'success' },
    low_stock: { label: '低库存', type: 'warning' },
    out_of_stock: { label: '缺货', type: 'error' },
  },
  active: {
    active: { label: '启用', type: 'success' },
    disabled: { label: '已停用', type: 'default' },
  },
  availability: {
    normal: { label: '正常可用', type: 'success' },
    quarantine: { label: '隔离（不计可用）', type: 'warning' },
  },
  lot: {
    active: { label: '正常', type: 'success' },
    archived: { label: '已归档', type: 'default' },
  },
  importType: {
    parts: { label: '物料档案', type: 'info' },
    opening_stock: { label: '期初库存', type: 'info' },
    bom: { label: 'BOM 导入', type: 'info' },
  },
  importStatus: {
    previewed: { label: '已预览', type: 'info' },
    committed: { label: '已提交', type: 'success' },
    failed: { label: '失败', type: 'error' },
  },
  importAction: {
    create: { label: '新建', type: 'success' },
    update: { label: '更新', type: 'info' },
    error: { label: '错误', type: 'error' },
  },
  auditResult: {
    success: { label: '成功', type: 'success' },
    failure: { label: '失败', type: 'error' },
  },
  rowResult: {
    created: { label: '已创建', type: 'success' },
    updated: { label: '已更新', type: 'info' },
    failed: { label: '失败', type: 'error' },
  },
  project: {
    active: { label: '进行中', type: 'success' },
    archived: { label: '已归档', type: 'default' },
  },
  bomVersion: {
    draft: { label: '草稿', type: 'info' },
    released: { label: '已发布', type: 'success' },
    archived: { label: '已归档', type: 'default' },
  },
  bomStatus: {
    active: { label: '启用', type: 'success' },
    archived: { label: '已归档', type: 'default' },
  },
  requestSource: {
    manual: { label: '手工', type: 'info' },
    shortage: { label: '缺料', type: 'warning' },
    low_stock: { label: '低库存', type: 'warning' },
  },
  requestState: {
    open: { label: '待处理', type: 'warning' },
    confirmed: { label: '已确认', type: 'success' },
    cancelled: { label: '已取消', type: 'default' },
  },
  orderState: {
    draft: { label: '草稿', type: 'info' },
    ordered: { label: '已下单', type: 'warning' },
    partially_received: { label: '部分收货', type: 'warning' },
    received: { label: '已收货', type: 'success' },
    cancelled: { label: '已取消', type: 'default' },
    closed_partial: { label: '部分关闭', type: 'default' },
  },
  receiptDisposition: {
    qualified: { label: '合格入库', type: 'success' },
    quarantine: { label: '隔离入库', type: 'warning' },
    rejected: { label: '拒收', type: 'error' },
  },
}

const props = withDefaults(
  defineProps<{
    kind: string
    value: string | null | undefined
    size?: 'small' | 'medium' | 'large'
  }>(),
  { size: 'small' },
)

const entry = computed<Entry>(() => {
  const value = props.value ?? ''
  if (props.kind === 'movement') {
    return { label: movementTypeLabel(value), type: movementTypeTagType(value) }
  }
  return MAPS[props.kind]?.[value] ?? { label: value || '—', type: 'default' }
})
</script>

<template>
  <NTag :type="entry.type" :size="size" :bordered="false">{{ entry.label }}</NTag>
</template>
