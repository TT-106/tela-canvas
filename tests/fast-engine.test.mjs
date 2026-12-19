/* fast-engine.js 的行为测试：用最小 DOM/fetch 桩在 node 里跑，不依赖浏览器。
 * 运行：node --test tests/fast-engine.test.mjs
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const SCRIPT = readFileSync(new URL("../web/fast-engine.js", import.meta.url), "utf8");
const FAST_BASE = "http://127.0.0.1:7417";
const ENGINE_LABEL = "加速引擎（ModelScope 多线程）";
const ORIGINAL_TEXT = "下载：单文件顺序 · Go 原生";
const PATCHED_TEXT = "下载：多线程并发 · " + ENGINE_LABEL;

class FakeText {
  constructor(value) {
    this.nodeValue = value;
  }
}

class FakeElement {
  constructor(children) {
    this.children = children || [];
  }
}

function createTimers() {
  let seq = 0;
  const pending = new Map();
  return {
    setTimeout(fn) {
      const id = ++seq;
      pending.set(id, fn);
      return id;
    },
    clearTimeout(id) {
      pending.delete(id);
    },
    run() {
      const queue = [...pending.values()];
      pending.clear();
      for (const fn of queue) fn();
    },
    get size() {
      return pending.size;
    }
  };
}

function createDocument(bodyText) {
  const text = new FakeText(bodyText);
  const body = new FakeElement([text]);
  const doc = {
    body,
    documentElement: new FakeElement([body]),
    text,
    walks: 0,
    createTreeWalker(root) {
      doc.walks += 1;
      const nodes = [];
      const visit = (element) => {
        for (const child of element.children) {
          if (child instanceof FakeText) nodes.push(child);
          else visit(child);
        }
      };
      visit(root);
      let index = 0;
      return { nextNode: () => (index < nodes.length ? nodes[index++] : null) };
    }
  };
  return doc;
}

function loadEngine(options) {
  const opts = options || {};
  const timers = createTimers();
  const document = createDocument(ORIGINAL_TEXT);
  const calls = [];
  let observer = null;

  const fetchImpl = (input, init) => {
    const url = typeof input === "string" ? input : (input && input.url) || "";
    calls.push({ url, init });
    if (url === FAST_BASE + "/api/fast/health") {
      if (opts.health === "down") return Promise.reject(new TypeError("Failed to fetch"));
      return Promise.resolve(new Response(JSON.stringify({ ok: true }), { status: 200 }));
    }
    if (url.startsWith(FAST_BASE) && opts.fastDownload) return opts.fastDownload(url, init);
    return Promise.resolve(
      new Response(JSON.stringify({ route: "native", engine: "Go 原生" }), { status: 200 })
    );
  };

  const window = {
    location: { href: "http://127.0.0.1:7416/" },
    fetch: fetchImpl,
    setTimeout: timers.setTimeout,
    clearTimeout: timers.clearTimeout,
    requestAnimationFrame: (fn) => timers.setTimeout(fn)
  };

  class Observer {
    constructor(callback) {
      this.callback = callback;
      observer = this;
    }
    observe() {}
    disconnect() {}
    trigger(records) {
      this.callback(records);
    }
  }

  const sandbox = {
    window,
    document,
    NodeFilter: { SHOW_TEXT: 4 },
    MutationObserver: Observer,
    URL,
    Headers,
    Response,
    AbortController,
    console
  };
  vm.createContext(sandbox);
  vm.runInContext(SCRIPT, sandbox, { filename: "fast-engine.js" });

  return {
    window,
    document,
    timers,
    calls,
    getObserver: () => observer
  };
}

async function settle(times = 4) {
  for (let i = 0; i < (times || 4); i += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

test("引擎可用时 /api/models/status 的 engine 字段显示加速引擎", async () => {
  const env = loadEngine();
  await settle();
  assert.equal(env.calls[0].url, FAST_BASE + "/api/fast/health");
  const resp = await env.window.fetch("/api/models/status");
  const body = await resp.json();
  assert.equal(body.engine, ENGINE_LABEL);
  assert.ok(env.calls.some((call) => call.url === "/api/models/status"));
});

test("引擎不可用时完全不介入", async () => {
  const env = loadEngine({ health: "down" });
  await settle();
  const resp = await env.window.fetch("/api/models/status");
  const body = await resp.json();
  assert.equal(body.engine, "Go 原生");
  assert.equal(env.document.walks, 0);
  assert.equal(env.getObserver(), null);
});

test("下载接口转发到 7417", async () => {
  let forwarded = "";
  const env = loadEngine({
    fastDownload: (url) => {
      forwarded = url;
      return Promise.resolve(new Response(JSON.stringify({ id: "fast_1" }), { status: 200 }));
    }
  });
  await settle();
  const resp = await env.window.fetch("/api/models/downloads", {
    method: "POST",
    body: JSON.stringify({ files: ["a.safetensors"] })
  });
  assert.equal((await resp.json()).id, "fast_1");
  assert.equal(forwarded, FAST_BASE + "/api/models/downloads");
});

test("加速引擎 5xx 时回退原生网关", async () => {
  const env = loadEngine({
    fastDownload: () => Promise.resolve(new Response("{}", { status: 503 }))
  });
  await settle();
  const resp = await env.window.fetch("/api/models/downloads", {
    method: "POST",
    body: JSON.stringify({ files: ["a.safetensors"] })
  });
  assert.equal(resp.status, 200);
  assert.equal((await resp.json()).route, "native");
  assert.ok(env.calls.some((call) => call.url === "/api/models/downloads"));
});

test("无关接口直接透传", async () => {
  const env = loadEngine();
  await settle();
  const before = env.calls.length;
  await env.window.fetch("/api/presets");
  assert.equal(env.calls.length, before + 1);
  assert.equal(env.calls[env.calls.length - 1].url, "/api/presets");
});

test("改文案节流：自身变更不再触发全量扫描，应用回退后能再改", async () => {
  const env = loadEngine();
  await settle();
  const observer = env.getObserver();
  assert.ok(observer, "引擎可用时应挂上 MutationObserver");

  observer.trigger([{ type: "childList", addedNodes: [{}] }]);
  env.timers.run();
  assert.equal(env.document.text.nodeValue, PATCHED_TEXT);
  assert.equal(env.document.walks, 1);

  // 自己写入产生的 characterData 变更不应再排一轮扫描
  observer.trigger([{ type: "characterData", target: env.document.text }]);
  env.timers.run();
  assert.equal(env.document.walks, 1);

  // 应用重新渲染回原文时要能再次改写
  env.document.text.nodeValue = ORIGINAL_TEXT;
  observer.trigger([{ type: "characterData", target: env.document.text }]);
  env.timers.run();
  assert.equal(env.document.walks, 2);
  assert.equal(env.document.text.nodeValue, PATCHED_TEXT);
});

test("同一帧多次 DOM 变更只排一次改写", async () => {
  const env = loadEngine();
  await settle();
  const observer = env.getObserver();
  observer.trigger([{ type: "childList", addedNodes: [{}] }]);
  const pendingAfterFirst = env.timers.size;
  observer.trigger([{ type: "childList", addedNodes: [{}] }]);
  assert.equal(env.timers.size, pendingAfterFirst);
  env.timers.run();
  assert.equal(env.document.walks, 1);
});
