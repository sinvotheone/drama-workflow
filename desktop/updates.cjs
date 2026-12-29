const RELEASES = 'https://github.com/sinvotheone/drama-workflow/releases'

function createUpdates(updater, currentVersion, countActive, logger = console) {
  let info = { currentVersion, phase: updater ? 'idle' : 'unsupported' }
  const state = () => ({ ...info })
  if (!updater) return { state, check: state, download: state, install: state }

  updater.autoDownload = false
  updater.autoInstallOnAppQuit = false
  updater.allowPrerelease = false
  updater.allowDowngrade = false

  const set = (phase, fields = {}) => {
    info = { currentVersion, phase, ...fields }
  }
  const describe = ({ version, releaseNotes }) => ({
    version,
    notes: (typeof releaseNotes === 'string' ? releaseNotes : Array.isArray(releaseNotes)
      ? releaseNotes.map(item => item.note).filter(Boolean).join('\n\n')
      : '').slice(0, 6000),
  })
  let update = {}
  let busy = false
  updater.on('error', error => {
    logger.error('Update error:', error)
    if (info.phase === 'installing') {
      set('ready', { ...update, message: '无法启动安装程序，请重试或从发布页手动安装。' })
    }
  })
  updater.on('download-progress', ({ percent }) => {
    if (info.phase === 'downloading' && Number.isFinite(percent)) {
      set('downloading', { ...update, progress: Math.min(100, Math.max(0, percent)) })
    }
  })

  return {
    state,
    async check() {
      if (busy || ['available', 'ready', 'installing'].includes(info.phase)) return state()
      busy = true
      set('checking')
      try {
        const result = await updater.checkForUpdates()
        if (result?.isUpdateAvailable === true) {
          update = describe(result.updateInfo)
          set('available', update)
        } else {
          update = {}
          set('current')
        }
      } catch (error) {
        logger.error('Update check failed:', error)
        set('error', { message: '无法检查更新，请检查网络连接后重试。' })
      } finally { busy = false }
      return state()
    },
    async download() {
      if (busy || info.phase !== 'available') return state()
      busy = true
      set('downloading', { ...update, progress: 0 })
      try {
        const files = await updater.downloadUpdate()
        if (!files?.length) throw new Error('Missing downloaded installer')
        set('ready', update)
      } catch (error) {
        logger.error('Update download failed:', error)
        set('available', { ...update, message: '更新下载失败，请重试，或前往 GitHub Releases 手动下载。' })
      } finally { busy = false }
      return state()
    },
    async install() {
      if (busy || info.phase !== 'ready') return state()
      busy = true
      try {
        const count = await countActive()
        if (count > 0) {
          set('ready', { ...update, message: `还有 ${count} 个排队或执行中的任务，请等任务结束后再更新。` })
        } else {
          set('installing', update)
          updater.quitAndInstall(true, true)
        }
      } catch (error) {
        logger.error('Update installation failed:', error)
        set('ready', { ...update, message: '无法确认任务状态或启动更新，请稍后重试。' })
      } finally { busy = false }
      return state()
    },
  }
}

module.exports = { createUpdates, RELEASES }
