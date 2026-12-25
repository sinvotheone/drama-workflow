const { app, BrowserWindow, dialog } = require('electron')
const { spawn } = require('node:child_process')
const path = require('node:path')
const { createInterface } = require('node:readline')
const { setTimeout: delay } = require('node:timers/promises')

const root = path.resolve(__dirname, '..')
let backend

function startBackend() {
  const python = process.platform === 'win32'
    ? path.join(root, '.venv', 'Scripts', 'python.exe')
    : path.join(root, '.venv', 'bin', 'python')
  backend = spawn(python, ['-m', 'backend.main'], {
    cwd: root,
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
        webPreferences: { contextIsolation: true, nodeIntegration: false },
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
