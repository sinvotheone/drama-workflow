const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('appUpdates', {
  state: () => ipcRenderer.invoke('updates:state'),
  check: () => ipcRenderer.invoke('updates:check'),
  download: () => ipcRenderer.invoke('updates:download'),
  install: () => ipcRenderer.invoke('updates:install'),
  openReleases: () => ipcRenderer.invoke('updates:open-releases'),
})

contextBridge.exposeInMainWorld('storageDialog', {
  revealTask: (kind, id) => ipcRenderer.invoke('reveal-task', kind, id),
  revealPath: path => ipcRenderer.invoke('reveal-path', path),
  chooseDirectory: () => ipcRenderer.invoke('choose-projects-dir'),
})
