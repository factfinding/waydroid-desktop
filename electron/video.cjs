const net = require("node:net");
const { trustedFrame } = require("./policy.cjs");

// One private Unix connection. Neither the renderer nor a web page chooses a
// filesystem path/host. Acknowledgement applies backpressure to the pixel stream.
function registerVideo(ipcMain, window, backend) {
  let socket = null;
  let generation = 0;
  const send = (value) => {
    if (!window.isDestroyed()) window.webContents.send("desktop:video", value);
  };
  const close = () => {
    generation++;
    socket?.destroy();
    socket = null;
  };
  ipcMain.handle("desktop:video-open", async (event) => {
    if (!trustedFrame(event.senderFrame, window))
      throw new Error("无效请求来源");
    close();
    const id = generation;
    const file = await backend.request("tabs-video");
    if (id !== generation) throw new Error("画面连接已取消");
    const channel = net.createConnection({ path: file });
    socket = channel;
    channel.pause();
    channel.on("data", (data) => {
      channel.pause();
      send({ id, data });
    });
    channel.on("error", (error) => send({ id, error: error.message }));
    channel.on("close", () => send({ id, closed: true }));
    await new Promise((resolve, reject) => {
      channel.once("connect", resolve);
      channel.once("error", reject);
    });
    return id;
  });
  ipcMain.on("desktop:video-data", (event, id, data) => {
    if (
      !trustedFrame(event.senderFrame, window) ||
      id !== generation ||
      !socket
    )
      return;
    if (
      !(data instanceof Uint8Array) ||
      data.length > 65536 ||
      socket.writableLength > 1024 * 1024
    ) {
      close();
      return;
    }
    socket.write(data);
  });
  ipcMain.on("desktop:video-ready", (event, id) => {
    if (trustedFrame(event.senderFrame, window) && id === generation)
      socket?.resume();
  });
  ipcMain.on("desktop:video-close", (event, id) => {
    if (trustedFrame(event.senderFrame, window) && id === generation) close();
  });
  window.webContents.on("did-start-navigation", close);
  window.on("closed", close);
  return close;
}
module.exports = { registerVideo };
