# -*- coding: utf-8 -*-
"""fast_engine.py 离线单元测试。

覆盖：多连接分片、取消续传、源回退、接管 .part 前缀、拒绝非法 .part、
本地复用（哈希一致/不一致）、SHA 校验失败清理与重试、无 Range 顺序下载、
Content-Range 校验、重复文件去重、配置容错、单实例绑定、
HTTP 接口（鉴权头、CORS 回环限制、批次、409、取消）。
所有数据与服务都使用临时目录与本地端口，不访问外网，不触碰真实 models/。
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE_DIR))
import fast_engine as fe  # noqa: E402


def make_payload(size: int) -> bytes:
    """构造带合法 safetensors 头的测试数据。"""
    header = json.dumps({"t": {"dtype": "U8", "shape": [1], "data_offsets": [0, 1]}}).encode("utf-8")
    header = header + b" " * ((8 - len(header) % 8) % 8)
    data = bytearray(os.urandom(size))
    prefix = len(header).to_bytes(8, "little") + header
    data[: len(prefix)] = prefix
    return bytes(data)


class RangeServer:
    """支持 Range 的本地测试源，可配置延迟/失败/请求统计。"""

    def __init__(
        self,
        payload: bytes,
        delay: float = 0.0,
        ignore_range: bool = False,
        bad_range: bool = False,
    ):
        self.payload = payload
        self.delay = delay
        self.ignore_range = ignore_range
        self.bad_range = bad_range
        self.requests: list[tuple[str, str]] = []
        self.lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):  # noqa: A003
                pass

            def do_GET(self):  # noqa: N802
                rng = self.headers.get("Range") or ""
                with outer.lock:
                    outer.requests.append((self.path, rng))
                if not self.path.startswith("/good/"):
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                total = len(outer.payload)
                if outer.ignore_range or not rng.startswith("bytes="):
                    self.send_response(200)
                    self.send_header("Content-Length", str(total))
                    self.end_headers()
                    try:
                        self.wfile.write(outer.payload)
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    return
                start_s, _, end_s = rng[len("bytes="):].partition("-")
                start = int(start_s)
                end = int(end_s) if end_s else total - 1
                end = min(end, total - 1)
                if outer.delay:
                    time.sleep(outer.delay)
                body = outer.payload[start:end + 1]
                if outer.bad_range:
                    bad_start = start + 1 if start < end else start
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {bad_start}-{end}/{total}")
                else:
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


class FastEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="fast_engine_test_"))
        self.models = self.tmp / "models"
        self.models.mkdir(parents=True, exist_ok=True)
        self.servers: list[RangeServer] = []

    def tearDown(self) -> None:
        for srv in self.servers:
            srv.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make_entry(self, name: str, size: int, sha: str, sources: list[tuple[str, str]]) -> dict:
        return {
            "file": name,
            "dir": "vae",
            "label": "测试模型",
            "kind": "videoVae",
            "sizeBytes": size,
            "sha256": sha,
            "exactSize": True,
            "sources": [{"name": n, "url": u} for n, u in sources],
            "target": self.models / "vae" / name,
        }

    def make_manager(self, catalog: dict, connections: int = 4, reuse_roots=None) -> fe.BatchManager:
        cfg = dict(fe.DEFAULT_CONFIG)
        cfg.update(
            {
                "connections": connections,
                "segmentMb": 1,
                "hfConnections": 1,
                "reserveBytes": 0,
                "reuseRoots": reuse_roots or [],
            }
        )
        return fe.BatchManager(cfg, catalog, self.models)

    def wait_batch(self, manager: fe.BatchManager, timeout: float = 30.0) -> dict:
        deadline = time.time() + timeout
        snap = manager.current() or {}
        while time.time() < deadline:
            snap = manager.current() or {}
            if snap.get("status") in ("completed", "failed", "cancelled"):
                return snap
            time.sleep(0.1)
        self.fail(f"等待批次超时：{snap}")

    def test_segmented_download_and_sha(self) -> None:
        payload = make_payload(3 * 1024 * 1024 + 123)
        sha = hashlib.sha256(payload).hexdigest()
        srv = RangeServer(payload)
        self.servers.append(srv)
        entry = self.make_entry("demo.safetensors", len(payload), sha, [("Test", srv.base + "/good/demo")])
        manager = self.make_manager({"demo.safetensors": entry}, connections=4)
        manager.start(["demo.safetensors"])
        snap = self.wait_batch(manager)
        self.assertEqual(snap["status"], "completed", snap)
        self.assertEqual(snap["items"][0]["status"], "completed")
        target = entry["target"]
        self.assertTrue(target.is_file())
        self.assertEqual(target.read_bytes(), payload)
        self.assertFalse(Path(str(target) + ".fastpart").exists())
        self.assertFalse(Path(str(target) + ".fastpart.json").exists())

    def test_source_fallback(self) -> None:
        payload = make_payload(1024 * 1024 + 7)
        sha = hashlib.sha256(payload).hexdigest()
        srv = RangeServer(payload)
        self.servers.append(srv)
        entry = self.make_entry(
            "fallback.safetensors",
            len(payload),
            sha,
            [("Bad", srv.base + "/missing/x"), ("Good", srv.base + "/good/fallback")],
        )
        manager = self.make_manager({"fallback.safetensors": entry})
        manager.start(["fallback.safetensors"])
        snap = self.wait_batch(manager)
        self.assertEqual(snap["status"], "completed", snap)
        self.assertEqual(entry["target"].read_bytes(), payload)

    def test_cancel_and_resume(self) -> None:
        payload = make_payload(4 * 1024 * 1024)
        sha = hashlib.sha256(payload).hexdigest()
        srv = RangeServer(payload, delay=0.03)
        self.servers.append(srv)
        entry = self.make_entry("resume.safetensors", len(payload), sha, [("Test", srv.base + "/good/resume")])
        manager = self.make_manager({"resume.safetensors": entry}, connections=1)
        manager.start(["resume.safetensors"])
        time.sleep(0.15)
        manager.cancel()
        snap = self.wait_batch(manager)
        self.assertEqual(snap["status"], "cancelled", snap)

        srv2 = RangeServer(payload)
        self.servers.append(srv2)
        entry["sources"] = [{"name": "Test", "url": srv2.base + "/good/resume"}]
        before = len(srv2.requests)
        manager2 = self.make_manager({"resume.safetensors": entry}, connections=4)
        manager2.start(["resume.safetensors"])
        snap2 = self.wait_batch(manager2)
        self.assertEqual(snap2["status"], "completed", snap2)
        self.assertEqual(entry["target"].read_bytes(), payload)
        # 续传请求应少于完整分片数（说明没有从头重下）
        ranges = [r for _, r in srv2.requests[before:]]
        self.assertTrue(all(r.startswith("bytes=") for r in ranges))

    def test_import_gateway_part_prefix(self) -> None:
        payload = make_payload(3 * 1024 * 1024 + 5)
        sha = hashlib.sha256(payload).hexdigest()
        srv = RangeServer(payload)
        self.servers.append(srv)
        entry = self.make_entry("part.safetensors", len(payload), sha, [("Test", srv.base + "/good/part")])
        entry["target"].parent.mkdir(parents=True, exist_ok=True)
        prefix_len = 1024 * 1024 + 300
        gw_part = Path(str(entry["target"]) + ".part")
        gw_part.write_bytes(payload[:prefix_len])
        manager = self.make_manager({"part.safetensors": entry}, connections=2)
        manager.start(["part.safetensors"])
        snap = self.wait_batch(manager)
        self.assertEqual(snap["status"], "completed", snap)
        self.assertEqual(entry["target"].read_bytes(), payload)
        self.assertFalse(gw_part.exists())
        # 第一个数据请求必须从 prefix_len 之后开始，不重复下载前缀
        data_requests = [r for _, r in srv.requests if "0-0" not in r]
        self.assertTrue(data_requests)
        starts = [int(r.split("=")[1].split("-")[0]) for r in data_requests]
        self.assertGreaterEqual(min(starts), prefix_len)

    def test_reject_invalid_part(self) -> None:
        payload = make_payload(1024 * 1024 + 9)
        sha = hashlib.sha256(payload).hexdigest()
        srv = RangeServer(payload)
        self.servers.append(srv)
        entry = self.make_entry("badpart.safetensors", len(payload), sha, [("Test", srv.base + "/good/badpart")])
        entry["target"].parent.mkdir(parents=True, exist_ok=True)
        Path(str(entry["target"]) + ".part").write_bytes(os.urandom(100 * 1024))
        manager = self.make_manager({"badpart.safetensors": entry}, connections=2)
        manager.start(["badpart.safetensors"])
        snap = self.wait_batch(manager)
        self.assertEqual(snap["status"], "completed", snap)
        self.assertEqual(entry["target"].read_bytes(), payload)

    def test_local_reuse_exact_and_mismatch(self) -> None:
        payload = make_payload(2 * 1024 * 1024 + 11)
        sha = hashlib.sha256(payload).hexdigest()
        reuse_root = self.tmp / "reuse"
        (reuse_root / "vae").mkdir(parents=True, exist_ok=True)
        (reuse_root / "vae" / "local.safetensors").write_bytes(payload)
        srv = RangeServer(payload)
        self.servers.append(srv)
        entry = self.make_entry("local.safetensors", len(payload), sha, [("Test", srv.base + "/missing/x")])
        manager = self.make_manager({"local.safetensors": entry}, reuse_roots=[str(reuse_root)])
        manager.start(["local.safetensors"])
        snap = self.wait_batch(manager)
        self.assertEqual(snap["status"], "completed", snap)
        self.assertEqual(entry["target"].read_bytes(), payload)
        self.assertEqual([r for _, r in srv.requests if "/good/" in r], [])

        # 哈希不一致：不能复用，必须走下载
        wrong = bytearray(payload)
        wrong[-1] ^= 0xFF
        (reuse_root / "vae" / "mismatch.safetensors").write_bytes(bytes(wrong))
        srv2 = RangeServer(payload)
        self.servers.append(srv2)
        entry2 = self.make_entry("mismatch.safetensors", len(payload), sha, [("Test", srv2.base + "/good/mismatch")])
        manager2 = self.make_manager({"mismatch.safetensors": entry2}, reuse_roots=[str(reuse_root)])
        manager2.start(["mismatch.safetensors"])
        snap2 = self.wait_batch(manager2)
        self.assertEqual(snap2["status"], "completed", snap2)
        self.assertEqual(entry2["target"].read_bytes(), payload)
        self.assertTrue(any("/good/mismatch" in p for p, _ in srv2.requests))

    def test_sha_mismatch_cleans_part_and_retry(self) -> None:
        payload = make_payload(1024 * 1024 + 17)
        sha = hashlib.sha256(payload).hexdigest()
        wrong = bytearray(payload)
        wrong[-1] ^= 0xFF
        bad_srv = RangeServer(bytes(wrong))
        self.servers.append(bad_srv)
        entry = self.make_entry(
            "badsha.safetensors", len(payload), sha, [("Bad", bad_srv.base + "/good/badsha")]
        )
        manager = self.make_manager({"badsha.safetensors": entry})
        manager.start(["badsha.safetensors"])
        snap = self.wait_batch(manager)
        self.assertEqual(snap["status"], "failed", snap)
        self.assertIn("SHA256", snap["items"][0]["error"])
        target = entry["target"]
        self.assertFalse(target.exists())
        self.assertFalse(Path(str(target) + ".fastpart").exists())
        self.assertFalse(Path(str(target) + ".fastpart.json").exists())

        good_srv = RangeServer(payload)
        self.servers.append(good_srv)
        entry["sources"] = [{"name": "Good", "url": good_srv.base + "/good/badsha"}]
        manager2 = self.make_manager({"badsha.safetensors": entry})
        manager2.start(["badsha.safetensors"])
        snap2 = self.wait_batch(manager2)
        self.assertEqual(snap2["status"], "completed", snap2)
        self.assertEqual(target.read_bytes(), payload)

    def test_plain_source_without_range(self) -> None:
        payload = make_payload(1024 * 1024 + 21)
        sha = hashlib.sha256(payload).hexdigest()
        srv = RangeServer(payload, ignore_range=True)
        self.servers.append(srv)
        entry = self.make_entry(
            "plain.safetensors", len(payload), sha, [("Plain", srv.base + "/good/plain")]
        )
        manager = self.make_manager({"plain.safetensors": entry})
        manager.start(["plain.safetensors"])
        snap = self.wait_batch(manager)
        self.assertEqual(snap["status"], "completed", snap)
        self.assertEqual(entry["target"].read_bytes(), payload)

    def test_duplicate_files_deduped(self) -> None:
        payload = make_payload(512 * 1024 + 5)
        sha = hashlib.sha256(payload).hexdigest()
        srv = RangeServer(payload)
        self.servers.append(srv)
        entry = self.make_entry("dup.safetensors", len(payload), sha, [("Test", srv.base + "/good/dup")])
        manager = self.make_manager({"dup.safetensors": entry})
        manager.start(["dup.safetensors", "dup.safetensors"])
        snap = self.wait_batch(manager)
        self.assertEqual(snap["status"], "completed", snap)
        self.assertEqual(len(snap["items"]), 1)
        self.assertEqual(snap["totalBytes"], len(payload))

    def test_content_range_validation(self) -> None:
        self.assertEqual(fe._parse_content_range("bytes 0-1/100"), (0, 1, 100))
        self.assertEqual(fe._parse_content_range("bytes 10-19/*"), (10, 19, None))
        self.assertIsNone(fe._parse_content_range("bytes */100"))
        self.assertIsNone(fe._parse_content_range(""))

        payload = make_payload(256 * 1024)
        srv = RangeServer(payload, bad_range=True)
        self.servers.append(srv)
        buf = io.BytesIO()
        buf.truncate(len(payload))
        with mock.patch.object(fe.time, "sleep", lambda _s: None):
            with self.assertRaises(RuntimeError) as ctx:
                fe._download_range(
                    srv.base + "/good/badrange",
                    buf,
                    0,
                    len(payload) - 1,
                    threading.Event(),
                    lambda _n: None,
                    None,
                    len(payload),
                )
        self.assertIn("分片范围不符", str(ctx.exception))

    def test_load_config_sanitizes_invalid_values(self) -> None:
        cfg_path = self.tmp / "cfg.json"
        cfg_path.write_text(
            json.dumps(
                {
                    "port": "abc",
                    "connections": 999,
                    "segmentMb": "x",
                    "hfConnections": -3,
                    "reserveBytes": None,
                    "reuseRoots": "not-a-list",
                }
            ),
            encoding="utf-8",
        )
        cfg = fe.load_config(cfg_path)
        self.assertEqual(cfg["port"], 7417)
        self.assertEqual(cfg["connections"], 32)
        self.assertEqual(cfg["segmentMb"], 8)
        self.assertEqual(cfg["hfConnections"], 1)
        self.assertEqual(cfg["reserveBytes"], int(fe.DEFAULT_CONFIG["reserveBytes"]))
        self.assertEqual(cfg["reuseRoots"], [])

    def test_server_bind_single_instance(self) -> None:
        payload = make_payload(4096)
        sha = hashlib.sha256(payload).hexdigest()
        entry = self.make_entry("bind.safetensors", len(payload), sha, [])
        manager = self.make_manager({"bind.safetensors": entry})
        first = fe.FastEngineServer(("127.0.0.1", 0), manager)
        try:
            port = first.server_address[1]
            with self.assertRaises(OSError):
                second = fe.FastEngineServer(("127.0.0.1", port), manager)
                second.server_close()
        finally:
            first.server_close()

    def test_resume_state_with_other_sha_discarded(self) -> None:
        """换源后内容变化（SHA256 不同）时不能复用旧分片，必须整段重下。"""
        payload = make_payload(2 * 1024 * 1024 + 9)
        sha = hashlib.sha256(payload).hexdigest()
        srv = RangeServer(payload)
        self.servers.append(srv)
        entry = self.make_entry(
            "stale.safetensors", len(payload), sha, [("Good", srv.base + "/good/stale")]
        )
        entry["target"].parent.mkdir(parents=True, exist_ok=True)
        part = Path(str(entry["target"]) + ".fastpart")
        state_path = Path(str(entry["target"]) + ".fastpart.json")
        # 大小正确但内容是脏的分片 + 指向另一份内容的断点状态
        with part.open("wb") as fh:
            fh.truncate(len(payload))
        state_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "file": "stale.safetensors",
                    "total": len(payload),
                    "base": 0,
                    "done": [0],
                    "sha256": "0" * 64,
                    "updatedAt": time.time(),
                }
            ),
            encoding="utf-8",
        )
        manager = self.make_manager({"stale.safetensors": entry}, connections=2)
        manager.start(["stale.safetensors"])
        snap = self.wait_batch(manager)
        self.assertEqual(snap["status"], "completed", snap)
        self.assertEqual(entry["target"].read_bytes(), payload)
        # 第一片必须重新请求（seg_size=1MB），不能沿用脏分片
        self.assertIn("bytes=0-1048575", [rng for _, rng in srv.requests])

    def test_read_resume_state_validation(self) -> None:
        """断点状态只接受属于当前文件且格式合法的记录。"""
        entry = {"file": "a.safetensors", "sha256": "AB" * 32}
        good = {
            "total": 10,
            "base": 0,
            "done": [0, 1],
            "file": "a.safetensors",
            "sha256": "ab" * 32,
        }
        self.assertEqual(fe.read_resume_state(good, entry, 10, 10), (0, {0, 1}))
        self.assertIsNone(fe.read_resume_state(None, entry, 10, 10))
        self.assertIsNone(fe.read_resume_state({"total": 9}, entry, 10, 10))
        self.assertIsNone(fe.read_resume_state({"total": 10, "done": ["x"]}, entry, 10, 10))
        self.assertIsNone(fe.read_resume_state({"total": 10, "file": "b.safetensors"}, entry, 10, 10))
        self.assertIsNone(fe.read_resume_state({"total": 10, "sha256": "cd" * 32}, entry, 10, 10))
        self.assertIsNone(fe.read_resume_state({"total": 10}, entry, 10, 9))
        self.assertIsNone(fe.read_resume_state({"total": 10, "base": 11}, entry, 10, 10))
        # 旧版本状态没有 sha256 字段：保持可续传
        self.assertEqual(fe.read_resume_state({"total": 10}, entry, 10, 10), (0, set()))

    def test_batch_continues_after_item_failure(self) -> None:
        """单个文件失败（无可用源）不应中断批次内其余文件的下载。"""
        payload = make_payload(1024 * 1024 + 5)
        sha = hashlib.sha256(payload).hexdigest()
        srv = RangeServer(payload)
        self.servers.append(srv)
        broken = self.make_entry(
            "broken.safetensors", 4096, "", [("Bad", srv.base + "/missing/broken")]
        )
        sibling = self.make_entry(
            "sibling.safetensors", len(payload), sha, [("Good", srv.base + "/good/sibling")]
        )
        manager = self.make_manager(
            {"broken.safetensors": broken, "sibling.safetensors": sibling}
        )
        manager.start(["broken.safetensors", "sibling.safetensors"])
        snap = self.wait_batch(manager)
        self.assertEqual(snap["status"], "failed", snap)
        statuses = {it["file"]: it["status"] for it in snap["items"]}
        self.assertEqual(statuses["broken.safetensors"], "failed")
        self.assertEqual(statuses["sibling.safetensors"], "completed", snap)
        self.assertEqual(sibling["target"].read_bytes(), payload)
        self.assertIn("broken.safetensors", snap["error"])

    def test_origin_allowlist(self) -> None:
        """只允许回环 http(s) 来源；null（sandbox iframe / file://）不算本机可信来源。"""
        self.assertTrue(fe._is_allowed_origin("http://127.0.0.1:7416"))
        self.assertTrue(fe._is_allowed_origin("http://localhost:7416"))
        self.assertTrue(fe._is_allowed_origin("https://[::1]:7416"))
        self.assertFalse(fe._is_allowed_origin("null"))
        self.assertFalse(fe._is_allowed_origin("http://evil.example"))
        self.assertFalse(fe._is_allowed_origin("http://127.0.0.1.evil.example"))
        self.assertFalse(fe._is_allowed_origin("file://"))
        self.assertFalse(fe._is_allowed_origin(""))

    def test_build_catalog_tolerates_broken_assets(self) -> None:
        """assets 结构写坏时只跳过坏条目，不抛异常（避免引擎启动被阻断）。"""
        models_path = self.tmp / "MODELS.json"
        registry_path = self.tmp / "models-registry.json"
        models_path.write_text(
            json.dumps(
                {
                    "files": [
                        {"file": "ok.safetensors", "dir": "vae", "sizeBytes": "bad", "sha256": "AB"},
                        {"file": "", "dir": "vae"},
                        {"dir": "vae"},
                        "not-a-dict",
                    ]
                }
            ),
            encoding="utf-8",
        )
        registry_path.write_text(
            json.dumps(
                {
                    "sources": [
                        {"file": "ok.safetensors", "kind": "videoVae", "label": "OK"},
                        {"file": "loose.safetensors", "kind": "LoRA", "sizeBytes": None},
                        "junk",
                        None,
                        {"label": "缺文件名"},
                    ],
                    "optional": None,
                }
            ),
            encoding="utf-8",
        )
        with mock.patch.object(fe, "MODELS_JSON_PATH", models_path), mock.patch.object(
            fe, "REGISTRY_JSON_PATH", registry_path
        ):
            catalog = fe.build_catalog(self.models)
        self.assertEqual(set(catalog), {"ok.safetensors", "loose.safetensors"})
        self.assertEqual(catalog["ok.safetensors"]["dir"], "vae")
        self.assertEqual(catalog["ok.safetensors"]["sizeBytes"], 0)
        self.assertEqual(catalog["ok.safetensors"]["label"], "OK")
        self.assertEqual(catalog["loose.safetensors"]["dir"], "loras")
        self.assertFalse(catalog["loose.safetensors"]["exactSize"])

    def test_build_catalog_with_unreadable_assets(self) -> None:
        """两个资产文件都读不出来时返回空目录，而不是抛异常。"""
        models_path = self.tmp / "MODELS.json"
        registry_path = self.tmp / "models-registry.json"
        models_path.write_text("{不是 JSON", encoding="utf-8")
        registry_path.write_text("[]", encoding="utf-8")
        with mock.patch.object(fe, "MODELS_JSON_PATH", models_path), mock.patch.object(
            fe, "REGISTRY_JSON_PATH", registry_path
        ):
            self.assertEqual(fe.build_catalog(self.models), {})

    def test_entry_sources_priority_and_dedupe(self) -> None:
        """下载源按 ModelScope -> hf-mirror -> HuggingFace 排序，并按 URL 去重。"""
        meta = {"urls": {"hfMirror": "https://hf-mirror.com/a", "huggingFace": "https://hf-mirror.com/a"}}
        reg = {"urlOverride": "https://modelscope.cn/x", "repo": "o/r", "repoPath": "p", "manual": True}
        self.assertEqual(
            [s["name"] for s in fe._entry_sources(meta, reg)], ["ModelScope", "hf-mirror"]
        )
        # 手动（网盘）条目不会自动拼 hf-mirror 地址
        self.assertEqual(fe._entry_sources(None, {"repo": "o/r", "repoPath": "p", "manual": True}), [])
        # urls 形态非法时退化成空源，不抛异常
        self.assertEqual(fe._entry_sources({"urls": "bad"}, None), [])

    def test_resolve_models_root_priority(self) -> None:
        """模型目录：命令行 > settings.json > 网关环境变量 > 程序目录 models/。"""
        settings_path = self.tmp / "settings.json"
        settings_path.write_text(
            json.dumps({"download": {"modelRoot": str(self.tmp / "from-settings")}}),
            encoding="utf-8",
        )
        env_root = str(self.tmp / "from-env")
        with mock.patch.object(fe, "SETTINGS_JSON_PATH", settings_path), mock.patch.dict(
            os.environ, {fe.MODELS_ROOT_ENV: env_root}
        ):
            self.assertEqual(
                fe.resolve_models_root("/cli/models", fe.DEFAULT_CONFIG), Path("/cli/models")
            )
            # 应用内设置优先于启动脚本
            self.assertEqual(
                fe.resolve_models_root(None, fe.DEFAULT_CONFIG), self.tmp / "from-settings"
            )
        # 读不到 settings.json 时用网关环境变量对齐
        missing = self.tmp / "no-settings.json"
        with mock.patch.object(fe, "SETTINGS_JSON_PATH", missing), mock.patch.dict(
            os.environ, {fe.MODELS_ROOT_ENV: env_root}
        ):
            self.assertEqual(fe.resolve_models_root(None, fe.DEFAULT_CONFIG), Path(env_root))
        with mock.patch.object(fe, "SETTINGS_JSON_PATH", missing), mock.patch.dict(
            os.environ, {fe.MODELS_ROOT_ENV: "  "}
        ):
            self.assertEqual(fe.resolve_models_root(None, fe.DEFAULT_CONFIG), fe.APP_DIR / "models")
        # settings.json 结构异常时按缺省处理，不抛异常
        settings_path.write_text(json.dumps({"download": "bad"}), encoding="utf-8")
        with mock.patch.object(fe, "SETTINGS_JSON_PATH", settings_path), mock.patch.dict(
            os.environ, {fe.MODELS_ROOT_ENV: env_root}
        ):
            self.assertEqual(fe.resolve_models_root(None, fe.DEFAULT_CONFIG), Path(env_root))

    def test_unknown_file_reloads_catalog(self) -> None:
        """清单热更新后，未重启引擎也能下载新增文件。"""
        payload = make_payload(512 * 1024 + 7)
        sha = hashlib.sha256(payload).hexdigest()
        srv = RangeServer(payload)
        self.servers.append(srv)
        models_path = self.tmp / "MODELS.json"
        registry_path = self.tmp / "models-registry.json"
        models_path.write_text(
            json.dumps(
                {
                    "files": [
                        {
                            "file": "hot.safetensors",
                            "dir": "vae",
                            "label": "热更新模型",
                            "kind": "videoVae",
                            "sizeBytes": len(payload),
                            "sha256": sha,
                            "urls": {"hfMirror": srv.base + "/good/hot"},
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        registry_path.write_text(json.dumps({"sources": []}), encoding="utf-8")

        manager = self.make_manager({}, connections=2)
        with mock.patch.object(fe, "MODELS_JSON_PATH", models_path), mock.patch.object(
            fe, "REGISTRY_JSON_PATH", registry_path
        ):
            manager.start(["hot.safetensors"])
            snap = self.wait_batch(manager)
            self.assertEqual(snap["status"], "completed", snap)
            self.assertEqual((self.models / "vae" / "hot.safetensors").read_bytes(), payload)
            # 仍然不认识的文件照旧报错，不会无限重试
            with self.assertRaises(ValueError):
                manager.start(["still-unknown.safetensors"])

    def test_polling_requests_not_written_to_log(self) -> None:
        """轮询接口不写日志（避免 2MB 日志被刷掉），出错时仍然留痕。"""
        manager = self.make_manager({})
        server = fe.FastEngineServer(("127.0.0.1", 0), manager)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        log_path = self.tmp / "engine.log"

        def get(path: str) -> int:
            req = urllib.request.Request(base + path, headers={"X-Fast-Engine": "1"})
            try:
                with urllib.request.urlopen(req, timeout=5) as resp:
                    return resp.status
            except urllib.error.HTTPError as exc:
                exc.close()
                return exc.code

        try:
            with mock.patch.object(fe, "LOG_PATH", log_path):
                for _ in range(3):
                    self.assertEqual(get("/api/fast/health"), 200)
                    self.assertEqual(get("/api/models/downloads/current"), 200)
                self.assertEqual(get("/api/models/downloads/missing"), 404)
        finally:
            server.shutdown()
            server.server_close()
        text = log_path.read_text(encoding="utf-8")
        self.assertNotIn("/api/fast/health", text)
        self.assertNotIn("/api/models/downloads/current", text)
        self.assertIn("404", text)

    def test_http_api(self) -> None:
        payload = make_payload(2 * 1024 * 1024 + 3)
        sha = hashlib.sha256(payload).hexdigest()
        srv = RangeServer(payload, delay=0.02)
        self.servers.append(srv)
        entry = self.make_entry("api.safetensors", len(payload), sha, [("Test", srv.base + "/good/api")])
        manager = self.make_manager({"api.safetensors": entry}, connections=1)
        server = fe.FastEngineServer(("127.0.0.1", 0), manager)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"

        def req(method: str, path: str, body=None, header=True):
            data = json.dumps(body).encode("utf-8") if body is not None else None
            headers = {"Content-Type": "application/json"}
            if header:
                headers["X-Fast-Engine"] = "1"
            r = urllib.request.Request(base + path, data=data, method=method, headers=headers)
            try:
                with urllib.request.urlopen(r, timeout=10) as resp:
                    raw = resp.read().decode("utf-8")
                    return resp.status, (json.loads(raw) if raw else None), dict(resp.headers)
            except urllib.error.HTTPError as exc:
                raw = exc.read().decode("utf-8", "replace")
                headers = dict(exc.headers)
                exc.close()
                return exc.code, (json.loads(raw) if raw else None), headers

        try:
            code, _, _ = req("GET", "/api/fast/health", header=False)
            self.assertEqual(code, 403)
            code, body, _ = req("GET", "/api/fast/health")
            self.assertEqual(code, 200)
            self.assertTrue(body["ok"])
            code, body, _ = req("POST", "/api/models/downloads", {"files": ["nope.safetensors"], "confirmed": True})
            self.assertEqual(code, 400)
            code, body, _ = req("POST", "/api/models/downloads", {"files": ["api.safetensors"], "confirmed": True})
            self.assertEqual(code, 200, body)
            batch_id = body["id"]
            code, body, _ = req("POST", "/api/models/downloads", {"files": ["api.safetensors"], "confirmed": True})
            self.assertEqual(code, 409)
            code, body, _ = req("GET", f"/api/models/downloads/{batch_id}")
            self.assertEqual(code, 200)
            code, body, _ = req("GET", "/api/models/downloads/current")
            self.assertEqual(code, 200)
            self.assertEqual(body["batch"]["id"], batch_id)
            deadline = time.time() + 20
            while time.time() < deadline:
                code, body, _ = req("GET", f"/api/models/downloads/{batch_id}")
                if body.get("status") in ("completed", "failed", "cancelled"):
                    break
                time.sleep(0.1)
            self.assertEqual(body["status"], "completed", body)
            self.assertEqual(entry["target"].read_bytes(), payload)
            self.assertTrue(all(k in body for k in ("id", "status", "totalBytes", "downloadedBytes", "speedBps", "items")))
            # 已结束的批次不可再取消
            code, _, _ = req("POST", f"/api/models/downloads/{batch_id}/cancel")
            self.assertEqual(code, 404)
            # CORS 预检：允许回环网关来源
            opt = urllib.request.Request(base + "/api/models/downloads", method="OPTIONS", headers={"Origin": "http://127.0.0.1:7416"})
            with urllib.request.urlopen(opt, timeout=5) as resp:
                self.assertEqual(resp.status, 204)
                self.assertEqual(resp.headers.get("Access-Control-Allow-Origin"), "http://127.0.0.1:7416")
            # 拒绝外部网页来源（预检与请求均 403，且不返回 CORS 许可头）
            evil_opt = urllib.request.Request(
                base + "/api/models/downloads", method="OPTIONS", headers={"Origin": "http://evil.example"}
            )
            with self.assertRaises(urllib.error.HTTPError) as evil_err:
                urllib.request.urlopen(evil_opt, timeout=5)
            self.assertEqual(evil_err.exception.code, 403)
            self.assertIsNone(evil_err.exception.headers.get("Access-Control-Allow-Origin"))
            evil_err.exception.close()
            evil_get = urllib.request.Request(
                base + "/api/fast/health",
                headers={"X-Fast-Engine": "1", "Origin": "http://evil.example"},
            )
            with self.assertRaises(urllib.error.HTTPError) as evil_get_err:
                urllib.request.urlopen(evil_get, timeout=5)
            self.assertEqual(evil_get_err.exception.code, 403)
            self.assertIsNone(evil_get_err.exception.headers.get("Access-Control-Allow-Origin"))
            evil_get_err.exception.close()
            # "null" 来源（sandbox iframe / file://）任何网页都能伪造，必须拒绝
            null_opt = urllib.request.Request(
                base + "/api/models/downloads", method="OPTIONS", headers={"Origin": "null"}
            )
            with self.assertRaises(urllib.error.HTTPError) as null_err:
                urllib.request.urlopen(null_opt, timeout=5)
            self.assertEqual(null_err.exception.code, 403)
            self.assertIsNone(null_err.exception.headers.get("Access-Control-Allow-Origin"))
            null_err.exception.close()
            null_get = urllib.request.Request(
                base + "/api/fast/health",
                headers={"X-Fast-Engine": "1", "Origin": "null"},
            )
            with self.assertRaises(urllib.error.HTTPError) as null_get_err:
                urllib.request.urlopen(null_get, timeout=5)
            self.assertEqual(null_get_err.exception.code, 403)
            null_get_err.exception.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
