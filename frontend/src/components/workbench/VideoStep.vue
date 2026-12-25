<script setup lang="ts">
import { computed } from 'vue'
import type { Asset, Shot } from '../../api/workflow'
import { assetKinds } from '../../workflow/steps'

const props = defineProps<{ shots: Shot[]; assets: Asset[] }>()
defineEmits<{ edit: [] }>()
const byId = computed(() => new Map(props.assets.map(item => [item.id, item])))
const duration = computed(() => props.shots.reduce((sum, shot) => sum + (shot.duration ?? 0), 0))
</script>

<template>
  <section class="wb-panel">
    <header>
      <h3>视频制作清单 · {{ shots.length }} 镜</h3>
      <span v-if="shots.length">{{ shots.every(shot => shot.duration) ? '共 ' + duration + ' 秒' : '部分时长待定' }}</span>
      <button class="secondary-button" @click="$emit('edit')">编辑分镜</button>
    </header>
    <div class="wb-list">
      <div v-if="!shots.length" class="wb-empty">
        <strong>本章还没有分镜</strong>
        <p>在「剧本转分镜」中保存分镜后，可在这里逐镜核对视频提示词和参考资产。</p>
      </div>
      <article v-for="(shot, index) in shots" :key="index" class="wb-item">
        <div class="wb-item-head">
          <strong>分镜 {{ String(index + 1).padStart(2, '0') }}</strong>
          <span>{{ shot.duration ? shot.duration + ' 秒' : '时长待定' }}</span>
          <span class="wb-meta">未生成</span>
        </div>
        <div class="video-description">{{ shot.prompt }}</div>
        <div class="asset-options">
          <span v-for="asset in shot.asset_ids.map(id => byId.get(id)!)" :key="asset.id" :title="asset.prompt">
            {{ assetKinds[asset.kind] }} · {{ asset.name }}
          </span>
          <small v-if="!shot.asset_ids.length">未引用资产</small>
        </div>
      </article>
    </div>
  </section>
</template>
