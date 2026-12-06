const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("ETF_NATIVE", {
  isApp: true,
  platform: process.platform,
  httpRequest: (opts) => ipcRenderer.invoke("etf:http-request", opts),
});
