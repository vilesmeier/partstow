<script setup lang="ts">
import { onMounted } from 'vue'

import PageHeader from '@/components/PageHeader.vue'
import ApiTokensPanel from '@/components/system/ApiTokensPanel.vue'
import { useMetaStore } from '@/stores/meta'

const meta = useMetaStore()

onMounted(() => {
  void meta.ensureLoaded()
})
</script>

<template>
  <div>
    <PageHeader
      title="API 令牌"
      subtitle="为脚本和自动化任务创建最小权限的 Bearer Token。令牌只在创建时显示一次，撤销、过期或用户被禁用后立即失效。"
    />
    <ApiTokensPanel />
  </div>
</template>
