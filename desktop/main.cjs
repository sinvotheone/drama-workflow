const { app, BrowserWindow, dialog, ipcMain, shell } = require('electron')
const { spawn } = require('node:child_process')
const path = require('node:path')
const { createInterface } = require('node:readline')
const { setTimeout: delay } = require('node:timers/promises')
const { createUpdates, RELEASES } = require('./updates.cjs')

const root = path.resolve(__dirname, '..')
if (process.platform === 'win32' && app.isPackaged) app.setAppUserModelId('io.github.sinvotheone.dramaworkflow')
let backend

function startBackend() {
  const backendRoot = app.isPackaged ? process.resourcesPath : root
  const python = app.isPackaged
    ? path.join(backendRoot, 'python', 'python.exe')
    : process.platform === 'win32'
    ? path.join(root, '.venv', 'Scripts', 'python.exe')
    : path.join(root, '.venv', 'bin', 'python')
  const env = { ...process.env }
  if (app.isPackaged && !env.DRAMA_WORKFLOW_DATA_DIR && !env.DRAMA_STUDIO_DATA_DIR) {
    env.DRAMA_WORKFLOW_DATA_DIR = process.platform === 'win32' && env.LOCALAPPDATA
      ? path.join(env.LOCALAPPDATA, 'DramaWorkflow')
      : app.getPath('userData')
  }
  backend = spawn(python, ['-m', 'backend.main'], {
    cwd: backendRoot,
    env,
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'inherit'],
  })

  return new Promise((resolve, reject) => {
    const stdout = createInterface({ input: backend.stdout })
    const timeout = setTimeout(() => reject(new Error('FastAPI 启动超时')), 15000)
    backend.once('error', reject)
    backend.once('exit', (code) => reject(new Error(`FastAPI 已退出（${code}）`)))
    stdout.once('line', (line) => {
      clearTimeout(timeout)
      const port = Number(line)
      if (!Number.isInteger(port) || port < 1 || port > 65535) {
        reject(new Error('FastAPI 未返回有效端口'))
        return
      }
      resolve(`http://127.0.0.1:${port}`)
    })
    backend.once('close', () => clearTimeout(timeout))
  })
}

async function openWindow() {
  const url = await startBackend()
  const deadline = Date.now() + 15000
  while (Date.now() < deadline) {
    const response = await fetch(`${url}/api/health`, {
      signal: AbortSignal.timeout(1000),
    }).catch(() => null)
    if (response?.ok) {
      const window = new BrowserWindow({
        width: 1240,
        height: 820,
        autoHideMenuBar: true,
        icon: path.join(__dirname, 'icon.ico'),
        webPreferences: {
          contextIsolation: true, nodeIntegration: false, preload: path.join(__dirname, 'preload.cjs'),
        },
      })
      ipcMain.handle('choose-projects-dir', async event => {
        if (event.sender !== window.webContents || event.senderFrame !== window.webContents.mainFrame ||
            new URL(event.senderFrame.url).origin !== url) return null
        const result = await dialog.showOpenDialog(window, {
          title: '选择项目存储目录', properties: ['openDirectory', 'createDirectory'],
        })
        return result.canceled ? null : result.filePaths[0]
      })
      ipcMain.handle('reveal-task', async (event, kind, id) => {
        if (event.sender !== window.webContents || event.senderFrame !== window.webContents.mainFrame ||
            new URL(event.senderFrame.url).origin !== url || !['image', 'video'].includes(kind) ||
            !Number.isSafeInteger(id) || id < 1) return false
        const response = await fetch(`${url}/api/tasks/${kind}/${id}`, { redirect: 'error' })
        if (!response.ok) return false
        const result = await response.json()
        if (!result.path) return false
        shell.showItemInFolder(result.path)
        return true
      })
      ipcMain.handle('reveal-path', async (event, value) => {
        if (event.sender !== window.webContents || event.senderFrame !== window.webContents.mainFrame ||
            new URL(event.senderFrame.url).origin !== url || typeof value !== 'string' || !path.isAbsolute(value)) return false
        const target = path.resolve(value)
        if (!require('node:fs').existsSync(target)) return false
        shell.openPath(target)
        return true
      })
      const updater = process.platform === 'win32' && app.isPackaged
        ? require('electron-updater').autoUpdater : null
      const updates = createUpdates(updater, app.getVersion(), async () => {
        const response = await fetch(`${url}/api/tasks/count`, {
          redirect: 'error', signal: AbortSignal.timeout(3000),
        })
        if (!response.ok) throw new Error('Task count unavailable')
        const count = await response.json()
        if (!Number.isSafeInteger(count) || count < 0) throw new Error('Invalid task count')
        return count
      })
      const updateHandlers = {
        'updates:state': updates.state,
        'updates:check': updates.check,
        'updates:download': updates.download,
        'updates:install': updates.install,
        'updates:open-releases': () => shell.openExternal(RELEASES),
      }
      for (const [channel, handler] of Object.entries(updateHandlers)) {
        ipcMain.handle(channel, event => {
          if (event.sender !== window.webContents || !event.senderFrame ||
              event.senderFrame !== window.webContents.mainFrame ||
              new URL(event.senderFrame.url).origin !== url) throw new Error('Unexpected IPC sender')
          return handler()
        })
      }
      window.once('closed', () => {
        for (const channel of Object.keys(updateHandlers)) ipcMain.removeHandler(channel)
        ipcMain.removeHandler('choose-projects-dir')
        ipcMain.removeHandler('reveal-task')
        ipcMain.removeHandler('reveal-path')
      })
      await window.loadURL(url)
      return
    }
    if (backend.exitCode !== null) break
    await delay(200)
  }
  throw new Error('FastAPI 健康检查失败')
}

app.whenReady().then(openWindow).catch((error) => {
  dialog.showErrorBox('Drama Studio 启动失败', error.message)
  app.quit()
})

app.on('window-all-closed', () => app.quit())
app.on('before-quit', () => backend?.kill())
