/* TelaCanvas 加速引擎前端接管脚本
 * 探测本机 127.0.0.1:7417 的加速引擎；不可用时完全不介入，保持原生 Go 下载引擎。
 * 可用时：
 *  - GET /api/models/status 的 engine 字段显示为加速引擎
 *  - /api/models/downloads* 转发到加速引擎（失败自动回退原生网关）
 *  - 把下载卡片文案「单文件顺序」「Go 原生」替换为多线程并发说明
 */
(function () {
  "use strict";
  var FAST_BASE = "http://127.0.0.1:7417";
  var FAST_HEADER = "X-Fast-Engine";
  var ENGINE_LABEL = "加速引擎（ModelScope 多线程）";

  if (typeof window === "undefined" || typeof window.fetch !== "function") return;
  var origFetch = window.fetch.bind(window);
  var fastReady = false;

  function isFastPath(pathname) {
    return (
      pathname === "/api/models/status" ||
      pathname === "/api/models/downloads" ||
      pathname === "/api/models/downloads/current" ||
      pathname.indexOf("/api/models/downloads/") === 0
    );
  }

  function parseUrl(input) {
    var raw = typeof input === "string" ? input : input && input.url ? input.url : "";
    if (!raw) return null;
    try {
      return new URL(raw, window.location.href);
    } catch (e) {
      return null;
    }
  }

  var PATCH_INTERVAL_MS = 300;
  var patchedText = typeof WeakMap === "function" ? new WeakMap() : null;
  var patchTimer = 0;
  var lastPatchAt = 0;

  function rewrite(value) {
    var next = value;
    if (next.indexOf("单文件顺序") !== -1) next = next.replace(/单文件顺序/g, "多线程并发");
    if (next.indexOf("Go 原生") !== -1) next = next.replace(/Go 原生/g, ENGINE_LABEL);
    return next;
  }

  function patchTextNodes() {
    if (!fastReady || !document.body) return 0;
    var walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null);
    var node;
    var changed = 0;
    while ((node = walker.nextNode())) {
      var value = node.nodeValue;
      if (!value) continue;
      var next = rewrite(value);
      if (next === value) continue;
      node.nodeValue = next;
      if (patchedText) patchedText.set(node, next);
      changed += 1;
    }
    return changed;
  }

  // 改文案会立刻产生新的 DOM 变更记录；节流到 300ms 一次，并把"自己写进去的文本"
  // 排除在触发条件外，避免画布频繁重绘时每帧全量扫描一次 DOM。
  function schedulePatch() {
    if (!fastReady || patchTimer) return;
    var wait = Math.max(0, PATCH_INTERVAL_MS - (Date.now() - lastPatchAt));
    patchTimer = window.setTimeout(function () {
      patchTimer = 0;
      lastPatchAt = Date.now();
      patchTextNodes();
    }, wait);
  }

  function isRelevant(record) {
    if (record.type === "characterData") {
      if (patchedText && patchedText.get(record.target) === record.target.nodeValue) return false;
      return true;
    }
    return !!(record.addedNodes && record.addedNodes.length);
  }

  function startObserver() {
    if (typeof MutationObserver === "undefined" || !document.documentElement) {
      schedulePatch();
      return;
    }
    var observer = new MutationObserver(function (records) {
      if (!fastReady) return;
      for (var i = 0; i < records.length; i++) {
        if (isRelevant(records[i])) {
          schedulePatch();
          return;
        }
      }
    });
    observer.observe(document.documentElement, {
      childList: true,
      subtree: true,
      characterData: true
    });
    schedulePatch();
  }

  var fastChecked = (function probeFast() {
    try {
      var controller = new AbortController();
      var timer = window.setTimeout(function () {
        controller.abort();
      }, 1500);
      return origFetch(FAST_BASE + "/api/fast/health", {
        method: "GET",
        headers: { "X-Fast-Engine": "1" },
        signal: controller.signal,
        mode: "cors",
        cache: "no-store"
      })
        .then(function (resp) {
          window.clearTimeout(timer);
          if (!resp || !resp.ok) return false;
          return resp
            .json()
            .then(function (data) {
              fastReady = !!(data && data.ok);
              if (fastReady) startObserver();
              return fastReady;
            })
            .catch(function () {
              return false;
            });
        })
        .catch(function () {
          window.clearTimeout(timer);
          return false;
        });
    } catch (e) {
      return Promise.resolve(false);
    }
  })();

  function forwardToFast(pathname, method, init, input) {
    var headers = new Headers(
      input && typeof input === "object" && input.headers ? input.headers : undefined
    );
    new Headers((init && init.headers) || undefined).forEach(function (value, key) {
      headers.set(key, value);
    });
    headers.set(FAST_HEADER, "1");
    var options = {
      method: method,
      headers: headers,
      mode: "cors",
      cache: "no-store"
    };
    if (init && init.signal) options.signal = init.signal;
    if (init && init.body !== undefined && init.body !== null) options.body = init.body;

    function send() {
      return origFetch(FAST_BASE + pathname, options).then(
        function (resp) {
          if (resp && resp.status >= 500) {
            return origFetch(input, init);
          }
          return resp;
        },
        function () {
          fastReady = false;
          return origFetch(input, init);
        }
      );
    }

    if (
      (!init || init.body === undefined || init.body === null) &&
      input &&
      typeof input === "object" &&
      input.body &&
      method !== "GET" &&
      method !== "HEAD"
    ) {
      return input
        .clone()
        .text()
        .then(function (text) {
          if (text) options.body = text;
          return send();
        })
        .catch(function () {
          return origFetch(input, init);
        });
    }
    return send();
  }

  window.fetch = function (input, init) {
    var url = parseUrl(input);
    if (!url || !isFastPath(url.pathname)) return origFetch(input, init);
    var method = ((init && init.method) || (input && input.method) || "GET").toUpperCase();
    var pathname = url.pathname;

    if (pathname === "/api/models/status" && method === "GET") {
      return fastChecked.then(function (ready) {
        return origFetch(input, init).then(function (resp) {
          if (!resp || !resp.ok || !ready) return resp;
          return resp
            .clone()
            .json()
            .then(function (data) {
              if (data && typeof data === "object") data.engine = ENGINE_LABEL;
              var headers = new Headers(resp.headers);
              headers.delete("content-length");
              headers.delete("content-encoding");
              return new Response(JSON.stringify(data), {
                status: resp.status,
                statusText: resp.statusText,
                headers: headers
              });
            })
            .catch(function () {
              return resp;
            });
        });
      });
    }

    var isDownloadApi =
      (pathname === "/api/models/downloads" && method === "POST") ||
      (pathname === "/api/models/downloads/current" && method === "GET") ||
      (pathname.indexOf("/api/models/downloads/") === 0 && (method === "GET" || method === "POST"));
    if (!isDownloadApi) return origFetch(input, init);

    return fastChecked.then(function (ready) {
      if (!ready) return origFetch(input, init);
      return forwardToFast(pathname, method, init, input);
    });
  };
})();
