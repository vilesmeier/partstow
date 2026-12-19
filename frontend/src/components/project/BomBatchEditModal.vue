<script setup lang="ts">
import { ref, watch } from 'vue'
import { NButton, NInput, NModal, useMessage } from 'naive-ui'

import { bomVersionsApi } from '@/api/endpoints'
import type {
  BomItemBatchRequest,
  BomItemBatchUpdate,
  BomItemCreate,
  BomItemView,
  BomVersionDetail,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { isPositiveDecimal } from '@/utils/workflow'

const props = defineProps<{
  show: boolean
  version: BomVersionDetail
}>()

const emit = defineEmits<{
  (event: 'update:show', value: boolean): void
  (event: 'saved', value: BomVersionDetail): void
}>()

const message = useMessage()
const rows = ref<EditableRow[]>([])
const error = ref<unknown>(null)
const saving = ref(false)
let sequence = 0

interface EditableRow {
  key: string
  itemId: string | null
  original: BomItemView | null
  designators: string
  quantity: string
  unit: string
  sortOrder: string
  rawMpn: string
  rawName: string
  rawPackage: string
  rawDescription: string
  rawSupplier: string
  rawSupplierSku: string
  note: string
  source: string
  lineNo: string
  dnp: boolean
  enabled: boolean
  deleted: boolean
}

function optional(value: string): string | null {
  return value.trim() || null
}

function fromItem(item: BomItemView): EditableRow {
  return {
    key: `item-${item.id}`,
    itemId: item.id,
    original: item,
    designators: item.designators ?? '',
    quantity: item.quantity,
    unit: item.unit,
    sortOrder: String(item.sort_order),
    rawMpn: item.raw_mpn ?? '',
    rawName: item.raw_name ?? '',
    rawPackage: item.raw_package ?? '',
    rawDescription: item.raw_description ?? '',
    rawSupplier: item.raw_supplier ?? '',
    rawSupplierSku: item.raw_supplier_sku ?? '',
    note: item.note ?? '',
    source: item.source ?? '',
    lineNo: item.line_no === null ? '' : String(item.line_no),
    dnp: item.dnp,
    enabled: item.enabled,
    deleted: false,
  }
}

function newRow(): EditableRow {
  sequence += 1
  return {
    key: `new-${sequence}`,
    itemId: null,
    original: null,
    designators: '',
    quantity: '1',
    unit: 'pcs',
    sortOrder: '',
    rawMpn: '',
    rawName: '',
    rawPackage: '',
    rawDescription: '',
    rawSupplier: '',
    rawSupplierSku: '',
    note: '',
    source: '',
    lineNo: '',
    dnp: false,
    enabled: true,
    deleted: false,
  }
}

function reset(): void {
  rows.value = props.version.items.map(fromItem)
  error.value = null
}

function addRow(): void {
  rows.value.push(newRow())
}

function removeRow(row: EditableRow): void {
  if (row.itemId) {
    row.deleted = !row.deleted
    return
  }
  rows.value = rows.value.filter((entry) => entry.key !== row.key)
}

function parseSortOrder(value: string): number | null | 'invalid' {
  const text = value.trim()
  if (!text) return null
  const parsed = Number(text)
  if (!Number.isInteger(parsed) || parsed < 0) return 'invalid'
  return parsed
}

function buildRequest(): { request: BomItemBatchRequest | null; problem: string | null } {
  const creates: BomItemCreate[] = []
  const updates: BomItemBatchUpdate[] = []
  const deletes: string[] = []
  for (const row of rows.value) {
    if (row.deleted) {
      if (row.itemId) deletes.push(row.itemId)
      continue
    }
    const quantity = row.quantity.trim()
    if (!isPositiveDecimal(quantity)) {
      return {
        request: null,
        problem: `位号 ${row.designators || '（未填写）'} 的数量须为大于 0 的合法十进制数`,
      }
    }
    const sortOrder = parseSortOrder(row.sortOrder)
    if (sortOrder === 'invalid') {
      return {
        request: null,
        problem: `位号 ${row.designators || '（未填写）'} 的排序须为不小于 0 的整数`,
      }
    }
    if (row.itemId && row.original) {
      const original = row.original
      const changes: BomItemBatchUpdate = { item_id: row.itemId }
      let any = false
      if (optional(row.designators) !== original.designators) {
        changes.designators = optional(row.designators)
        any = true
      }
      if (quantity !== original.quantity) {
        changes.quantity = quantity
        any = true
      }
      if (!row.unit.trim()) {
        return {
          request: null,
          problem: `位号 ${row.designators || '（未填写）'} 的计量单位不能为空`,
        }
      }
      if (row.unit.trim() !== original.unit) {
        changes.unit = row.unit.trim()
        any = true
      }
      if (row.dnp !== original.dnp) {
        changes.dnp = row.dnp
        any = true
      }
      if (row.enabled !== original.enabled) {
        changes.enabled = row.enabled
        any = true
      }
      if (optional(row.rawDescription) !== original.raw_description) {
        changes.raw_description = optional(row.rawDescription)
        any = true
      }
      if (optional(row.rawSupplier) !== original.raw_supplier) {
        changes.raw_supplier = optional(row.rawSupplier)
        any = true
      }
      if (optional(row.rawSupplierSku) !== original.raw_supplier_sku) {
        changes.raw_supplier_sku = optional(row.rawSupplierSku)
        any = true
      }
      if (optional(row.note) !== original.note) {
        changes.note = optional(row.note)
        any = true
      }
      if (optional(row.source) !== original.source) {
        changes.source = optional(row.source)
        any = true
      }
      const lineNo = row.lineNo.trim() === '' ? null : Number(row.lineNo.trim())
      if (lineNo !== null && (!Number.isInteger(lineNo) || lineNo < 0)) {
        return {
          request: null,
          problem: `位号 ${row.designators || '（未填写）'} 的源行号须为不小于 0 的整数`,
        }
      }
      if (lineNo !== original.line_no) {
        changes.line_no = lineNo
        any = true
      }
      if (sortOrder !== null && sortOrder !== original.sort_order) {
        changes.sort_order = sortOrder
        any = true
      }
      if (optional(row.rawMpn) !== original.raw_mpn) {
        changes.raw_mpn = optional(row.rawMpn)
        any = true
      }
      if (optional(row.rawName) !== original.raw_name) {
        changes.raw_name = optional(row.rawName)
        any = true
      }
      if (optional(row.rawPackage) !== original.raw_package) {
        changes.raw_package = optional(row.rawPackage)
        any = true
      }
      if (any) updates.push(changes)
      continue
    }
    if (!row.designators.trim() && !row.rawMpn.trim() && !row.rawName.trim()) {
      return {
        request: null,
        problem: '新增行须至少填写位号、原始型号或原始名称之一',
      }
    }
    creates.push({
      quantity,
      unit: row.unit.trim() || null,
      designators: optional(row.designators),
      raw_mpn: optional(row.rawMpn),
      raw_name: optional(row.rawName),
      raw_package: optional(row.rawPackage),
      raw_description: optional(row.rawDescription),
      raw_supplier: optional(row.rawSupplier),
      raw_supplier_sku: optional(row.rawSupplierSku),
      note: optional(row.note),
      source: optional(row.source),
      line_no: row.lineNo.trim() === '' ? null : Number(row.lineNo.trim()),
      dnp: row.dnp,
      enabled: row.enabled,
      ...(sortOrder !== null ? { sort_order: sortOrder } : {}),
    })
  }
  if (!creates.length && !updates.length && !deletes.length) {
    return { request: null, problem: '没有需要提交的变更' }
  }
  return {
    request: { creates, updates, deletes, expected_revision: props.version.revision },
    problem: null,
  }
}

async function save(): Promise<void> {
  if (saving.value) return
  error.value = null
  const { request, problem } = buildRequest()
  if (problem || !request) {
    message.warning(problem ?? '没有需要提交的变更')
    return
  }
  saving.value = true
  try {
    const result = await bomVersionsApi.batchItems(props.version.id, request)
    message.success(
      `已保存：新增 ${result.created} 行，更新 ${result.updated} 行，删除 ${result.deleted} 行`,
    )
    emit('saved', result.version)
    emit('update:show', false)
  } catch (err) {
    error.value = err
  } finally {
    saving.value = false
  }
}

function close(): void {
  if (saving.value) return
  emit('update:show', false)
}

watch(
  () => props.show,
  (visible) => {
    if (visible) reset()
  },
)
</script>

<template>
  <NModal
    :show="props.show"
    preset="card"
    :title="`批量编辑 BOM 明细 · ${props.version.bom_code} ${props.version.version}`"
    :style="{ width: 'min(1280px, calc(100vw - 24px))' }"
    :mask-closable="!saving"
    @update:show="(value: boolean) => emit('update:show', value)"
  >
    <div class="ps-stack" style="gap: 12px">
      <ErrorAlert :error="error" title="批量保存 BOM 明细失败" />
      <div class="ps-hint-box">
        可同时修改多行的位号、数量、单位、DNP、启用状态、排序、原始描述/供应商和备注，并新增或删除行。
        服务端按最终状态校验位号唯一性并原子提交；物料匹配、子 BOM 选择等请使用“编辑”进入单行编辑。
        DNP 行保留在 BOM 与导出中，但不计入缺料需求。
      </div>
      <div class="ps-row">
        <NButton size="small" type="primary" secondary @click="addRow">新增行</NButton>
        <span class="ps-muted">
          共 {{ rows.length }} 行，标记删除 {{ rows.filter((row) => row.deleted).length }} 行
        </span>
      </div>
      <div class="ps-table-wrap">
        <table class="ps-table">
          <thead>
            <tr>
              <th>物料 / 子 BOM</th>
              <th>位号</th>
              <th>数量</th>
              <th>单位</th>
              <th>DNP</th>
              <th>启用</th>
              <th>排序</th>
              <th>原始型号</th>
              <th>原始名称</th>
              <th>原始封装</th>
              <th>原始描述</th>
              <th>供应商</th>
              <th>供应商料号</th>
              <th>备注</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="row in rows"
              :key="row.key"
              :style="row.deleted ? 'opacity: 0.5' : ''"
            >
              <td class="ps-wrap" style="min-width: 160px">
                <template v-if="row.original?.part">
                  <span class="ps-mono">{{ row.original.part.internal_code }}</span>
                  <div class="ps-muted">{{ row.original.part.name }}</div>
                </template>
                <template v-else-if="row.original?.child_version">
                  <span>
                    子 BOM {{ row.original.child_version.project_code }}/{{
                      row.original.child_version.bom_code
                    }}@{{ row.original.child_version.version }}
                  </span>
                  <div class="ps-muted">{{ row.original.child_version.bom_name }}</div>
                </template>
                <template v-else-if="row.original">
                  <span class="ps-muted">未匹配物料</span>
                  <div class="ps-muted">
                    {{ row.original.raw_mpn || row.original.raw_name || '—' }}
                  </div>
                </template>
                <span v-else class="ps-muted">新增行</span>
              </td>
              <td style="min-width: 140px">
                <NInput
                  v-model:value="row.designators"
                  size="small"
                  :disabled="row.deleted"
                  placeholder="例如 R1-R3, C1"
                />
              </td>
              <td style="min-width: 90px">
                <NInput
                  v-model:value="row.quantity"
                  size="small"
                  :disabled="row.deleted"
                />
              </td>
              <td style="min-width: 90px">
                <NInput
                  v-model:value="row.unit"
                  size="small"
                  :disabled="row.deleted"
                />
              </td>
              <td class="ps-check-cell">
                <input
                  v-model="row.dnp"
                  type="checkbox"
                  class="ps-checkbox"
                  :disabled="row.deleted"
                  :aria-label="`DNP ${row.designators || row.key}`"
                />
              </td>
              <td class="ps-check-cell">
                <input
                  v-model="row.enabled"
                  type="checkbox"
                  class="ps-checkbox"
                  :disabled="row.deleted"
                  :aria-label="`启用 ${row.designators || row.key}`"
                />
              </td>
              <td style="min-width: 70px">
                <NInput
                  v-model:value="row.sortOrder"
                  size="small"
                  :disabled="row.deleted"
                  placeholder="可选"
                />
              </td>
              <td style="min-width: 120px">
                <NInput
                  v-model:value="row.rawMpn"
                  size="small"
                  :disabled="row.deleted"
                />
              </td>
              <td style="min-width: 120px">
                <NInput
                  v-model:value="row.rawName"
                  size="small"
                  :disabled="row.deleted"
                />
              </td>
              <td style="min-width: 100px">
                <NInput
                  v-model:value="row.rawPackage"
                  size="small"
                  :disabled="row.deleted"
                />
              </td>
              <td style="min-width: 140px">
                <NInput v-model:value="row.rawDescription" size="small" :disabled="row.deleted" />
              </td>
              <td style="min-width: 120px">
                <NInput v-model:value="row.rawSupplier" size="small" :disabled="row.deleted" />
              </td>
              <td style="min-width: 120px">
                <NInput v-model:value="row.rawSupplierSku" size="small" :disabled="row.deleted" />
              </td>
              <td style="min-width: 120px">
                <NInput v-model:value="row.note" size="small" :disabled="row.deleted" />
              </td>
              <td>
                <button type="button" class="ps-link" @click="removeRow(row)">
                  {{ row.itemId ? (row.deleted ? '撤销删除' : '删除') : '移除' }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="ps-actions" style="justify-content: flex-end">
        <NButton :disabled="saving" @click="close">取消</NButton>
        <NButton type="primary" :loading="saving" @click="save">保存批量修改</NButton>
      </div>
    </div>
  </NModal>
</template>
