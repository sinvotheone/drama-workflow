const assert = require('node:assert/strict')
const { EventEmitter } = require('node:events')
const test = require('node:test')
const { createUpdates } = require('../desktop/updates.cjs')

test('development can read the version without using GitHub', async () => {
  const updates = createUpdates(null, '0.2.1')
  assert.deepEqual(await updates.check(), { currentVersion: '0.2.1', phase: 'unsupported' })
})

test('requires separate confirmation to download and install, and protects active tasks', async () => {
  const updater = new EventEmitter()
  updater.checkForUpdates = async () => ({
    isUpdateAvailable: true, updateInfo: { version: '0.2.2', releaseNotes: 'Notes' },
  })
  let finishDownload
  updater.downloadUpdate = () => new Promise(resolve => { finishDownload = resolve })
  let installs = 0
  updater.quitAndInstall = (...args) => { assert.deepEqual(args, [true, true]); installs++ }
  let count = 2
  const updates = createUpdates(updater, '0.2.1', async () => count, { error() {} })
  assert.equal(updater.autoDownload, false)
  assert.equal(updater.autoInstallOnAppQuit, false)
  assert.equal((await updates.check()).phase, 'available')
  assert.equal(finishDownload, undefined)
  assert.equal((await updates.install()).phase, 'available')
  const download = updates.download()
  updater.emit('download-progress', { percent: 48 })
  assert.equal(updates.state().progress, 48)
  finishDownload(['installer.exe'])
  assert.equal((await download).phase, 'ready')
  assert.match((await updates.install()).message, /2/)
  assert.equal(installs, 0)
  count = 0
  assert.equal((await updates.install()).phase, 'installing')
  assert.equal(installs, 1)
  updater.emit('error', new Error('Installer failed'))
  assert.equal(updates.state().phase, 'ready')
})

test('allows retry after a network or download failure', async () => {
  const updater = new EventEmitter()
  updater.checkForUpdates = async () => { throw new Error('offline') }
  updater.downloadUpdate = async () => { throw new Error('offline') }
  const updates = createUpdates(updater, '0.2.1', async () => 0, { error() {} })
  assert.equal((await updates.check()).phase, 'error')
  updater.checkForUpdates = async () => ({ isUpdateAvailable: false })
  assert.equal((await updates.check()).phase, 'current')
  updater.checkForUpdates = async () => ({
    isUpdateAvailable: true, updateInfo: { version: '0.2.2' },
  })
  assert.equal((await updates.check()).phase, 'available')
  assert.equal((await updates.download()).phase, 'available')
  updater.downloadUpdate = async () => ['installer.exe']
  assert.equal((await updates.download()).phase, 'ready')
})
