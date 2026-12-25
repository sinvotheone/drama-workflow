import type { PromptStage } from '../api/settings'
import type { Asset, Step } from '../api/workflow'

export interface StepDefinition {
  id: Step
  name: string
  prompt?: PromptStage
}

export const steps: StepDefinition[] = [
  { id: 'novel_split', name: '切分原文' },
  { id: 'script_rewrite', name: '小说转剧本', prompt: 'rewrite' },
  { id: 'assets', name: '提取资产与生图', prompt: 'assets' },
  { id: 'storyboard', name: '剧本转分镜', prompt: 'storyboard' },
  { id: 'video', name: '分镜生视频' },
]

export const stepName = (id: Step) => steps.find(item => item.id === id)?.name
export const assetKinds: Record<Asset['kind'], string> = { character: '人物', scene: '场景', prop: '物品' }
