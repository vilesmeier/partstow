<script setup lang="ts">
import { computed } from 'vue'
import { NAlert } from 'naive-ui'

import { apiErrorDetailLines, apiErrorMessage, apiErrorRequestId } from '@/utils/errors'

const props = defineProps<{
  error: unknown
  title?: string
}>()

const message = computed(() => (props.error ? apiErrorMessage(props.error) : ''))
const detailLines = computed(() => (props.error ? apiErrorDetailLines(props.error) : []))
const requestId = computed(() => (props.error ? apiErrorRequestId(props.error) : null))
</script>

<template>
  <NAlert v-if="error" type="error" :title="title ?? '操作失败'" :bordered="false">
    <div>{{ message }}</div>
    <div v-for="line in detailLines" :key="line" class="ps-error-extra">· {{ line }}</div>
    <div v-if="requestId" class="ps-error-extra">
      请求编号：<span class="ps-mono">{{ requestId }}</span>
    </div>
  </NAlert>
</template>
