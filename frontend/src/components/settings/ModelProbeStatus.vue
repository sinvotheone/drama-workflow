<script setup lang="ts">
import type { ProbeResult } from '../../api/modelChannels'

defineProps<{ result: ProbeResult }>()
</script>

<template>
  <p class="probe-result" role="status">
    <template v-if="result.ok">
      {{ result.suggested_base_url ? '补上 /v1 后测试通过' : '测试通过' }}（HTTP {{ result.status_code }}，JSON）
    </template>
    <template v-else>
      {{ result.error || '未收到 HTTP 响应' }}
      <span v-if="result.status_code !== null">（HTTP {{ result.status_code }}）</span>
    </template>
  </p>
  <p v-if="result.suggested_base_url" class="probe-suggestion">
    建议 Base URL <code>{{ result.suggested_base_url }}</code>
  </p>
</template>
