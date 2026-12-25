<script setup lang="ts">
import { nextTick, ref } from 'vue'
import type { Asset, Shot } from '../../api/workflow'
import { assetKinds } from '../../workflow/steps'

const props = defineProps<{ script: string; shots: Shot[] }>()
const assets = defineModel<Asset[]>({ required: true })
const list = ref<HTMLElement>()

async function add(kind: Asset['kind']) {
  assets.value.push({ id: crypto.randomUUID(), kind, name: '', prompt: '' })
  await nextTick()
  list.value?.querySelector<HTMLInputElement>('article:last-child input')?.focus()
}

function used(id: string) {
  return props.shots.some(shot => shot.asset_ids.includes(id))
}

function remove(index: number) {
  const item = assets.value[index]
  if (!used(item.id) && (!(item.prompt || item.name) || window.confirm('删除此项资产？'))) {
    assets.value.splice(index, 1)
  }
}
</script>

<template>
  <div class="stage-columns">
    <section class="wb-panel">
      <header><h3>本章剧本</h3></header>
      <div class="wb-reading" tabindex="0">{{ script || '在「小说转剧本」中保存本章剧本后，可在这里对照原稿整理资产。' }}</div>
    </section>
    <section class="wb-panel">
      <header>
        <h3>资产清单 · {{ assets.length }}</h3>
        <div class="wb-actions">
          <button v-for="(name, kind) in assetKinds" :key="kind" class="secondary-button" @click="add(kind)">＋ {{ name }}</button>
        </div>
      </header>
      <div ref="list" class="wb-list">
        <div v-if="!assets.length" class="wb-empty">
          <strong>添加本章人物、场景和物品</strong>
          <p>先整理名称和生图提示词，下一步可以将资产绑定到分镜。生图接口待接入。</p>
        </div>
        <article v-for="(item, index) in assets" :key="item.id" class="wb-item">
          <div class="wb-item-head">
            <select v-model="item.kind" aria-label="资产类型">
              <option v-for="(name, kind) in assetKinds" :key="kind" :value="kind">{{ name }}</option>
            </select>
            <input v-model="item.name" placeholder="资产名称" aria-label="资产名称" maxlength="160">
            <button class="secondary-button" :disabled="used(item.id)" @click="remove(index)"
              :title="used(item.id) ? '先在分镜中取消引用' : '删除资产'">{{ used(item.id) ? '分镜已引用' : '删除' }}</button>
          </div>
          <textarea v-model="item.prompt" aria-label="生图提示词" rows="4" placeholder="生图提示词" />
        </article>
      </div>
    </section>
  </div>
</template>
