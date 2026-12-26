<script setup lang="ts">
import type { ModelChannel, ProbeResult } from '../../api/modelChannels'
import ModelProbeStatus from './ModelProbeStatus.vue'

defineProps<{ channel: ModelChannel; protocolName?: string; testing: boolean; result?: ProbeResult }>()
defineEmits<{ edit: []; test: []; remove: [] }>()
</script>

<template>
  <article class="channel-row">
    <div class="channel-details">
      <div class="channel-name">
        <h4>{{ channel.name }}</h4>
        <span class="channel-key">{{ protocolName || '未配置协议' }}</span>
        <span v-if="channel.has_api_key" class="channel-key">已配置密钥</span>
      </div>
      <p class="channel-url">{{ channel.base_url }}</p>
      <ul v-if="channel.models.length" class="model-tags" aria-label="可用模型">
        <li v-for="model in channel.models" :key="model">{{ model }}</li>
      </ul>
      <p v-else class="channel-empty">尚未添加模型</p>
      <ModelProbeStatus v-if="result" :result="result" />
    </div>
    <div class="channel-actions">
      <button v-if="channel.protocol_id !== 'tianyue'" class="secondary-button" type="button" :disabled="testing" @click="$emit('test')">{{ testing ? '测试中…' : '测试' }}</button>
      <button class="quiet-button" type="button" :disabled="testing" @click="$emit('edit')">编辑</button>
      <button class="quiet-button" type="button" :disabled="testing" @click="$emit('remove')">删除</button>
    </div>
  </article>
</template>
