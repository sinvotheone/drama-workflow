const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('storageDialog', {
  revealTask: (kind, id) => ipcRenderer.invoke('reveal-task', kind, id),
  chooseDirectory: () => ipcRenderer.invoke('choose-projects-dir'),
})
