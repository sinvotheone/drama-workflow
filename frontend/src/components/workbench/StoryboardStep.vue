<script setup lang="ts">
import { nextTick, ref } from 'vue'
import type { Asset, Shot } from '../../api/workflow'
import { assetKinds } from '../../workflow/steps'

defineProps<{ script: string; assets: Asset[] }>()
const shots = defineModel<Shot[]>({ required: true })
const list = ref<HTMLElement>()

async function add() {
  shots.value.push({ prompt: '', duration: null, asset_ids: [] })
  await nextTick()
  list.value?.querySelector<HTMLTextAreaElement>('article:last-child textarea')?.focus()
}

function toggleAsset(shot: Shot, id: string) {
  const index = shot.asset_ids.indexOf(id)
  if (index === -1) shot.asset_ids.push(id)
  else shot.asset_ids.splice(index, 1)
}

function shift(index: number, offset: number) {
  const [shot] = shots.value.splice(index, 1)
  shots.value.splice(index + offset, 0, shot)
}

function remove(index: number) {
  if (!shots.value[index].prompt || window.confirm('删除此分镜？')) shots.value.splice(index, 1)
}
</script>

<template>
  <div class="stage-columns">
    <section class="wb-panel">
      <header><h3>本章剧本</h3><span>{{ assets.length }} 项资产可引用</span></header>
      <div class="wb-reading" tabindex="0">{{ script || '本章还没有剧本，可以返回「小说转剧本」填写。' }}</div>
    </section>
    <section class="wb-panel">
      <header>
        <h3>分镜 · {{ shots.length }}</h3>
        <button class="secondary-button" @click="add">＋ 新增分镜</button>
      </header>
      <div ref="list" class="wb-list">
        <div v-if="!shots.length" class="wb-empty">
          <strong>从第一个镜头开始</strong>
          <p>添加视频提示词、镜头时长和引用资产，按播放顺序排列分镜。</p>
        </div>
        <article v-for="(shot, index) in shots" :key="index" class="wb-item">
          <div class="wb-item-head">
            <strong>分镜 {{ String(index + 1).padStart(2, '0') }}</strong>
            <label>时长
              <input type="number" min="1" step="1" :value="shot.duration" placeholder="可选"
                @input="shot.duration = ($event.target as HTMLInputElement).value === '' ? null : Number(($event.target as HTMLInputElement).value)"> 秒
            </label>
            <div class="wb-actions">
              <button class="secondary-button" :disabled="!index" aria-label="上移" @click="shift(index, -1)">↑</button>
              <button class="secondary-button" :disabled="index + 1 === shots.length" aria-label="下移" @click="shift(index, 1)">↓</button>
              <button class="secondary-button" @click="remove(index)">删除</button>
            </div>
          </div>
          <textarea v-model="shot.prompt" aria-label="视频提示词" rows="5" placeholder="视频提示词" />
          <div v-if="assets.length" class="asset-options">
            <label v-for="item in assets" :key="item.id" :title="item.prompt">
              <input type="checkbox" :checked="shot.asset_ids.includes(item.id)" @change="toggleAsset(shot, item.id)">{{ assetKinds[item.kind] }} · {{ item.name }}
            </label>
          </div>
          <span v-else class="wb-meta">在上一步添加资产后，可在此勾选引用。</span>
        </article>
      </div>
    </section>
  </div>
</template>
