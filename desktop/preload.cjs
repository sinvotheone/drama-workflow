const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('storageDialog', {
  chooseDirectory: () => ipcRenderer.invoke('choose-projects-dir'),
})
