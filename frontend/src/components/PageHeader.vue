<script setup lang="ts">
defineProps<{
  title: string
  subtitle?: string
}>()
</script>

<template>
  <div class="ps-page-header">
    <div>
      <h1 class="ps-page-title">{{ title }}</h1>
      <p v-if="subtitle" class="ps-page-subtitle">{{ subtitle }}</p>
    </div>
    <div v-if="$slots.extra" class="ps-page-extra">
      <slot name="extra" />
    </div>
  </div>
</template>
