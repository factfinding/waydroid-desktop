const test = require("node:test");
const assert = require("node:assert/strict");
const { EventEmitter, once } = require("node:events");
const net = require("node:net");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { registerVideo } = require("../electron/video.cjs");

test("private video requires a trusted frame and applies receive backpressure", async () => {
  const directory = await fs.mkdtemp(
    path.join(os.tmpdir(), "desktop-video-test-"),
  );
  const file = path.join(directory, "video.sock");
  const server = net.createServer();
  server.listen(file);
  await once(server, "listening");
  const ipc = new EventEmitter();
  const handlers = {};
  ipc.handle = (name, callback) => {
    handlers[name] = callback;
  };
  const window = new EventEmitter();
  window.isDestroyed = () => false;
  window.webContents = new EventEmitter();
  const messages = new EventEmitter();
  window.webContents.send = (_name, value) => messages.emit("data", value);
  window.webContents.mainFrame = { url: "waydroid://app/index.html" };
  const event = { senderFrame: window.webContents.mainFrame };
  const requests = [];
  const close = registerVideo(ipc, window, {
    request: async (method) => {
      requests.push(method);
      return file;
    },
  });
  let peer;
  try {
    await assert.rejects(
      handlers["desktop:video-open"]({
        senderFrame: { url: "https://untrusted.test" },
      }),
    );
    assert.deepEqual(requests, []);
    const accepted = once(server, "connection");
    const id = await handlers["desktop:video-open"](event);
    [peer] = await accepted;
    let count = 0;
    messages.on("data", (value) => {
      if (value.data) count++;
    });
    peer.write(Buffer.from("RFB 003.008\n"));
    await new Promise((resolve) => setTimeout(resolve, 20));
    assert.equal(count, 0, "stream starts only after renderer subscribes");
    let received = once(messages, "data");
    ipc.emit("desktop:video-ready", event, id);
    assert.equal((await received)[0].data.toString(), "RFB 003.008\n");
    peer.write(Buffer.from("next"));
    await new Promise((resolve) => setTimeout(resolve, 20));
    assert.equal(count, 1, "unacknowledged chunk pauses Unix reads");
    received = once(messages, "data");
    ipc.emit("desktop:video-ready", event, id);
    assert.equal((await received)[0].data.toString(), "next");
    const input = once(peer, "data");
    ipc.emit("desktop:video-data", event, id, new Uint8Array([1, 2, 3]));
    assert.deepEqual([...(await input)[0]], [1, 2, 3]);
    const ended = once(peer, "end");
    ipc.emit("desktop:video-data", event, id, new Uint8Array(65537));
    await ended;
  } finally {
    close();
    peer?.destroy();
    await new Promise((resolve) => server.close(resolve));
    await fs.rm(directory, { recursive: true });
  }
});
