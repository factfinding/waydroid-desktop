const { spawn } = require("node:child_process");
const { createInterface } = require("node:readline");
const path = require("node:path");

class Backend {
  constructor(root, onEvent) {
    const installed = root === "/usr/lib/waydroid-desktop/shell";
    this.nextID = 1;
    this.pending = new Map();
    this.dead = false;
    // Never use a shell, a renderer-provided executable, or a network listener.
    const args = installed
      ? ["/usr/libexec/waydroid-desktop-bridge"]
      : [
          "-I",
          "-c",
          "import sys; sys.path.insert(0, sys.argv[1]); from waydroid_desktop.bridge import main; main()",
          path.join(root, "src"),
        ];
    this.child = spawn("/usr/bin/python3", args, {
      stdio: ["pipe", "pipe", "pipe"],
    });
    createInterface({ input: this.child.stdout }).on("line", (line) => {
      try {
        const message = JSON.parse(line);
        if (message.event) {
          onEvent(message);
          return;
        }
        const callbacks = this.pending.get(message.id);
        if (!callbacks) return;
        this.pending.delete(message.id);
        if (message.error) callbacks.reject(new Error(message.error));
        else callbacks.resolve(message.result);
      } catch {
        onEvent({ event: "progress", message: "后端返回了无法识别的数据" });
      }
    });
    this.child.stderr.on("data", (data) =>
      onEvent({ event: "progress", message: data.toString().slice(-4000) }),
    );
    this.child.on("error", (error) => this.fail(error));
    this.child.on("exit", () =>
      this.fail(new Error("本地服务已退出，请重新打开应用")),
    );
    this.child.stdin.on("error", (error) => this.fail(error));
  }
  fail(error) {
    this.dead = true;
    for (const callback of this.pending.values()) callback.reject(error);
    this.pending.clear();
  }
  request(method, params = {}) {
    if (this.dead)
      return Promise.reject(new Error("本地服务不可用，请重新打开应用"));
    const id = this.nextID++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.child.stdin.write(JSON.stringify({ id, method, params }) + "\n");
    });
  }
  close() {
    this.child.stdin.end();
  }
}
module.exports = { Backend };
