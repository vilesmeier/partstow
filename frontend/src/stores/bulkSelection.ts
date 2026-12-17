import { ref } from 'vue'
import { defineStore } from 'pinia'

export interface BulkSelectionTarget {
  part_id: string
  revision: number
  internal_code: string
  name: string
}

/** Carries checked parts (with their revisions) from the list to the bulk-edit page. */
export const useBulkSelectionStore = defineStore('bulkSelection', () => {
  const targets = ref<BulkSelectionTarget[]>([])

  function setTargets(items: BulkSelectionTarget[]): void {
    targets.value = items
  }

  function remove(partId: string): void {
    targets.value = targets.value.filter((item) => item.part_id !== partId)
  }

  function clear(): void {
    targets.value = []
  }

  return { targets, setTargets, remove, clear }
})
