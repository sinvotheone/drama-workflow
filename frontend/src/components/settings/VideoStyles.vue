<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { videoStyles, type VideoStyle } from '../../api/videoStyles'

const rows = ref<VideoStyle[]>([])
const selected = computed(() => rows.value.find(s => s.active))
const dialog = ref<HTMLDialogElement>()
const id = ref<number | null>(null)
const name = ref('')
const prompt = ref('')
const busy = ref(false)
const error = ref('')
const loaded = ref(false)

async function update(action: () => Promise<VideoStyle[]>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    rows.value = await action()
    loaded.value = true
    dialog.value?.close()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '风格设置失败'
  } finally { busy.value = false }
}

onMounted(() => update(videoStyles.list))

function edit(row?: VideoStyle) {
  id.value = row?.id ?? null
  name.value = row?.name ?? ''
  prompt.value = row?.prompt ?? ''
  error.value = ''
  dialog.value?.showModal()
}

function remove(row: VideoStyle) {
  const notice = row.active ? '删除后，新提交的视频将不附带风格提示词。' : ''
  if (window.confirm('删除风格「' + row.name + '」？' + notice)) update(() => videoStyles.remove(row.id))
}
</script>

<template>
  <section class="settings-panel styles" aria-label="视频风格提示词">
    <header class="panel-heading">
      <div>
        <h2>视频风格提示词</h2>
        <p>选中即保存。所有项目新提交的视频都会在参考关系和分镜正文前加上该风格，不影响资产生图。</p>
      </div>
      <button class="primary-button" :disabled="busy || !loaded" @click="edit()">＋ 新增风格</button>
    </header>
    <div class="panel-form">
      <fieldset v-if="loaded" :disabled="busy" aria-label="当前视频风格">
        <label><input type="radio" name="video-style" :checked="!selected" @change="update(() => videoStyles.select(null))">不使用风格</label>
        <article v-for="row in rows" :key="row.id" :class="{ active: row.active }">
          <div class="line">
            <label><input type="radio" name="video-style" :checked="!!row.active"
              @change="update(() => videoStyles.select(row.id))">{{ row.name }}</label>
            <button @click="edit(row)">编辑</button>
            <button class="remove" @click="remove(row)">删除</button>
          </div>
          <details>
            <summary>查看提示词 · {{ Array.from(row.prompt).length }} 字</summary>
            <p>{{ row.prompt }}</p>
          </details>
        </article>
      </fieldset>
      <p v-if="error" role="alert">{{ error }} <button @click="update(videoStyles.list)">重新读取</button></p>
    </div>
    <dialog ref="dialog" aria-label="编辑视频风格" @cancel="busy && $event.preventDefault()" @close="error = ''">
      <form @submit.prevent="update(() => videoStyles.save(id, name, prompt))">
        <h2>{{ id === null ? '新增风格' : '编辑风格' }}</h2>
        <label class="field">风格名称<input v-model="name" required maxlength="100" placeholder="例如 仿真人"></label>
        <label class="field">风格提示词<textarea v-model="prompt" required rows="9" placeholder="描述光线、画面质感和拍摄风格"></textarea></label>
        <p v-if="error" role="alert">{{ error }}</p>
        <div class="form-actions">
          <button type="button" class="secondary-button" :disabled="busy" @click="dialog?.close()">取消</button>
          <button class="primary-button" :disabled="busy || !name.trim() || !prompt.trim()">保存风格</button>
        </div>
      </form>
    </dialog>
  </section>
</template>

<style scoped>
.styles { margin: 20px 0; font-size: 14px; }
.panel-heading, .line, fieldset label { display: flex; align-items: center; gap: 12px; }
.panel-heading { justify-content: space-between; flex-wrap: wrap; }
.panel-form { padding-top: 0; }
.panel-form fieldset { gap: 10px; }
fieldset > label { padding: 6px 14px; }
fieldset label { cursor: pointer; font-weight: 600; flex: 1; overflow-wrap: anywhere; min-width: 0; }
input[type=radio] { margin: 0; width: 16px; height: 16px; accent-color: #5048db; flex-shrink: 0; }
article { border: 1px solid var(--line); padding: 12px 13px; border-radius: 10px; }
.active { background: #f6f6ff; border-color: #ada9ed; }
.line button { border: none; color: #5048db; background: transparent; padding: 5px; }
.line .remove, [role=alert] { color: #ae3434; }
details { margin: 5px 0 0 28px; color: var(--muted); line-height: 1.7; }
summary { cursor: pointer; font-size: 13px; }
details p { white-space: pre-wrap; overflow-wrap: anywhere; margin: 8px 0 0; }
dialog { border: 0; width: min(640px, 94vw); border-radius: 16px; padding: 24px; color: inherit; }
dialog::backdrop { background: #10183066; }
h2 { margin: 0; font-size: 20px; }
.field { margin-top: 18px; }
textarea { width: 100%; padding: 12px; resize: vertical; font-size: 14px; font-family: inherit; line-height: 1.7; font-weight: 400; border: 1px solid var(--line); border-radius: 8px; }
</style>
