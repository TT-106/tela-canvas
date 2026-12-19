# -*- coding: utf-8 -*-
"""TelaCanvas 加速下载引擎。

功能：
- 读取 MODELS.json / assets/models-registry.json 的模型清单与下载源；
- 优先 ModelScope 多连接分片下载（Range），支持断点续传、源回退、SHA256 校验；
- 复用本机已有模型（大小 + SHA256 完全一致才复制）；
- HTTP 服务模式（默认 127.0.0.1:7417）接管应用内模型下载接口；
- CLI 模式可直接列出缺失项或下载指定文件。

用法：
    python fast_engine.py --serve
    python fast_engine.py --list
    python fast_engine.py --files a.safetensors,b.safetensors
    python fast_engine.py --all-missing
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import queue
import re
import shutil
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Optional

ENGINE_DIR = Path(__file__).resolve().parent
APP_DIR = ENGINE_DIR.parent
DEFAULT_CONFIG_PATH = ENGINE_DIR / "config.json"
MODELS_JSON_PATH = APP_DIR / "MODELS.json"
REGISTRY_JSON_PATH = APP_DIR / "assets" / "models-registry.json"
SETTINGS_JSON_PATH = APP_DIR / "data" / "settings" / "settings.json"
LOG_PATH = ENGINE_DIR / "fast_engine.log"
USER_AGENT = "Mozilla/5.0 (TelaCanvas FastEngine)"
ENGINE_NAME = "TelaCanvas 加速引擎"
MODELS_ROOT_ENV = "TELA_CANVAS_TELA_MODELS"

KIND_DIRS = {
    "checkpoint": "diffusion_models",
    "textEncoder": "text_encoders",
    "videoVae": "vae",
    "audioVae": "vae",
    "imageVae": "vae",
    "flashVae": "vae",
    "LoRA": "loras",
    "adapter": "loras",
    "upscaler": "diffusion_models",
    "latentUpscaler": "latent_upscale_models",
    "modelPatch": "model_patches",
    "previewVae": "vae_approx",
}

DEFAULT_CONFIG: dict[str, Any] = {
    "host": "127.0.0.1",
    "port": 7417,
    "connections": 8,
    "segmentMb": 8,
    "hfConnections": 16,
    "reserveBytes": 1073741824,
    "reuseRoots": [],
}


class CancelledError(Exception):
    """用户取消下载。"""


class BatchBusyError(ValueError):
    """已有下载任务进行中。"""


def log(message: str, echo: bool = False) -> None:
    """写入引擎日志（超过 2MB 自动轮转），可选同时打印到控制台。"""
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}"
    try:
        if LOG_PATH.exists() and LOG_PATH.stat().st_size > 2 * 1024 * 1024:
            old = LOG_PATH.with_name(LOG_PATH.name + ".old")
            try:
                if old.exists():
                    old.unlink()
                LOG_PATH.replace(old)
            except OSError:
                pass
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass
    if echo:
        print(line, flush=True)


def load_json(path: Path, default: Any = None) -> Any:
    """读取 JSON 文件，失败时返回默认值。"""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def _int_option(value: Any, default: int, low: int, high: Optional[int] = None) -> int:
    """把配置值安全转换为整数并限制范围，非法值回退默认值。"""
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    number = max(low, number)
    return min(high, number) if high is not None else number


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    """加载引擎配置并与默认值合并。"""
    cfg = dict(DEFAULT_CONFIG)
    raw = load_json(path, {}) or {}
    if isinstance(raw, dict):
        cfg.update(raw)
    cfg["host"] = str(cfg.get("host") or DEFAULT_CONFIG["host"])
    cfg["port"] = _int_option(cfg.get("port"), int(DEFAULT_CONFIG["port"]), 1, 65535)
    cfg["connections"] = _int_option(cfg.get("connections"), int(DEFAULT_CONFIG["connections"]), 1, 32)
    cfg["segmentMb"] = _int_option(cfg.get("segmentMb"), int(DEFAULT_CONFIG["segmentMb"]), 1)
    cfg["hfConnections"] = _int_option(cfg.get("hfConnections"), int(DEFAULT_CONFIG["hfConnections"]), 1, 64)
    cfg["reserveBytes"] = _int_option(cfg.get("reserveBytes"), int(DEFAULT_CONFIG["reserveBytes"]), 0)
    roots = cfg.get("reuseRoots")
    if not isinstance(roots, list):
        roots = []
    cfg["reuseRoots"] = [str(r) for r in roots if isinstance(r, str) and r.strip()]
    return cfg


def resolve_models_root(cli_value: Optional[str], config: dict[str, Any]) -> Path:
    """确定模型根目录：命令行 > settings.json > 网关环境变量 > 默认 models/。

    网关启动脚本会把 --tela-models 同步到 TELA_CANVAS_TELA_MODELS；当引擎读不到
    settings.json（例如网关用了自定义 --data-dir）时，用这个变量对齐模型目录，
    避免把几十 GB 模型下到程序目录下的默认 models/。
    """
    if cli_value:
        return Path(cli_value).expanduser()
    settings = _as_dict(load_json(SETTINGS_JSON_PATH, {}))
    for key in ("download", "system"):
        section = _as_dict(settings.get(key))
        if section.get("modelRoot"):
            return Path(str(section["modelRoot"]))
    env_root = (os.environ.get(MODELS_ROOT_ENV) or "").strip()
    if env_root:
        return Path(env_root).expanduser()
    return APP_DIR / "models"


def _as_dict(value: Any) -> dict[str, Any]:
    """把资产文件里的对象字段收敛成 dict，非法形态当空处理。"""
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    """把资产文件里的数组字段收敛成 list，非法形态当空处理。"""
    return value if isinstance(value, list) else []


def _to_int(value: Any, default: int = 0) -> int:
    """把资产文件里的数值字段安全转成 int。"""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _dedupe_sources(sources: list[dict[str, str]]) -> list[dict[str, str]]:
    """按 URL 去重并保持优先级顺序。"""
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for src in sources:
        url = (src.get("url") or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        out.append({"name": src.get("name") or "source", "url": url})
    return out


def _entry_sources(
    meta: Optional[dict[str, Any]], reg: Optional[dict[str, Any]]
) -> list[dict[str, str]]:
    """按优先级组合 ModelScope / hf-mirror / HuggingFace 下载源并去重。"""
    meta = _as_dict(meta)
    urls = _as_dict(meta.get("urls"))
    reg = _as_dict(reg)
    sources: list[dict[str, str]] = []
    if reg.get("urlOverride"):
        sources.append({"name": "ModelScope", "url": str(reg["urlOverride"])})
    if urls.get("modelscope"):
        sources.append({"name": "ModelScope", "url": str(urls["modelscope"])})
    if urls.get("hfMirror"):
        sources.append({"name": "hf-mirror", "url": str(urls["hfMirror"])})
    elif reg.get("repo") and reg.get("repoPath") and not reg.get("manual"):
        sources.append(
            {
                "name": "hf-mirror",
                "url": f"https://hf-mirror.com/{reg['repo']}/resolve/main/{reg['repoPath']}",
            }
        )
    if urls.get("huggingFace"):
        sources.append({"name": "HuggingFace", "url": str(urls["huggingFace"])})
    return _dedupe_sources(sources)


def build_catalog(models_root: Path) -> dict[str, dict[str, Any]]:
    """合并 MODELS.json 与 models-registry.json，生成文件 -> 条目目录。

    assets/ 支持热更新，结构写坏时只跳过坏条目，不让引擎启动直接崩掉。
    """
    models_doc = _as_dict(load_json(MODELS_JSON_PATH, {}))
    models_by_file = {
        str(f["file"]): f
        for f in _as_list(models_doc.get("files"))
        if isinstance(f, dict) and f.get("file")
    }
    registry = _as_dict(load_json(REGISTRY_JSON_PATH, {}))
    reg_entries = [
        reg
        for reg in _as_list(registry.get("sources")) + _as_list(registry.get("optional"))
        if isinstance(reg, dict)
    ]

    catalog: dict[str, dict[str, Any]] = {}
    for reg in reg_entries:
        name = reg.get("file")
        if not name:
            continue
        name = str(name)
        meta = models_by_file.get(name)
        if isinstance(meta, dict):
            dir_name = str(meta.get("dir") or KIND_DIRS.get(reg.get("kind"), "diffusion_models"))
            label = str(reg.get("label") or meta.get("label") or name)
            size_bytes = _to_int(meta.get("sizeBytes"))
            sha256 = str(meta.get("sha256") or "")
            exact_size = True
        else:
            dir_name = KIND_DIRS.get(str(reg.get("kind") or ""), "diffusion_models")
            label = str(reg.get("label") or name)
            size_bytes = _to_int(reg.get("sizeBytes"))
            sha256 = str(reg.get("sha256") or "")
            exact_size = False

        catalog[name] = {
            "file": name,
            "dir": dir_name,
            "label": label,
            "kind": str(reg.get("kind") or ""),
            "sizeBytes": size_bytes,
            "sha256": sha256,
            "exactSize": exact_size,
            "sources": _entry_sources(meta if isinstance(meta, dict) else None, reg),
            "target": models_root / dir_name / name,
        }

    # MODELS.json 里有但注册表没列的文件也纳入目录
    for name, meta in models_by_file.items():
        if name in catalog or not isinstance(meta, dict):
            continue
        dir_name = str(meta.get("dir") or "diffusion_models")
        catalog[name] = {
            "file": name,
            "dir": dir_name,
            "label": str(meta.get("label") or name),
            "kind": str(meta.get("kind") or ""),
            "sizeBytes": _to_int(meta.get("sizeBytes")),
            "sha256": str(meta.get("sha256") or ""),
            "exactSize": True,
            "sources": _entry_sources(meta, None),
            "target": models_root / dir_name / name,
        }
    return catalog


def is_installed(entry: dict[str, Any]) -> bool:
    """判断模型文件是否已完整存在。"""
    target: Path = entry["target"]
    try:
        if not target.is_file():
            return False
        size = target.stat().st_size
    except OSError:
        return False
    if entry.get("exactSize") and entry.get("sizeBytes"):
        return size == int(entry["sizeBytes"])
    if entry.get("sizeBytes"):
        return size >= int(entry["sizeBytes"]) * 0.99
    return size > 0


def _disk_free_bytes(path: Path) -> Optional[int]:
    """返回目标路径所在磁盘的可用空间；目录尚不存在时向上取最近存在的父目录。"""
    probe = path
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    try:
        return shutil.disk_usage(str(probe)).free
    except OSError:
        return None


def _cleanup_download_aux(final: Path) -> None:
    """清理指定正式文件旁边的临时文件与断点状态。"""
    candidates = [
        Path(str(final) + suffix)
        for suffix in (".fastpart", ".fastpart.json", ".fastpart.reuse", ".part")
    ]
    try:
        candidates.extend(final.parent.glob(final.name + ".fastpart.json*.tmp"))
    except OSError:
        pass
    for extra in candidates:
        try:
            if extra.exists():
                extra.unlink()
        except OSError:
            pass


def read_resume_state(
    state: Any, entry: dict[str, Any], total: int, part_size: int
) -> Optional[tuple[int, set[int]]]:
    """校验并解析断点状态，返回 (base, done)；不属于当前文件/内容时返回 None。

    断点目录是按文件名复用的，换源后同名文件的内容可能已经变了。只有总大小、
    文件名、SHA256 都对得上才允许续传；旧版本写入的状态没有 sha256 字段，此时
    退化成"文件名 + 大小"判定，保持既有断点可用。
    """
    if not isinstance(state, dict) or part_size != total:
        return None
    try:
        if int(state.get("total") or 0) != total:
            return None
        base = int(state.get("base") or 0)
        done = {int(x) for x in state.get("done") or []}
    except (TypeError, ValueError):
        return None
    if not 0 <= base <= total or any(idx < 0 for idx in done):
        return None
    name = state.get("file")
    if name and str(name) != str(entry.get("file") or ""):
        return None
    expected_sha = str(entry.get("sha256") or "").lower()
    state_sha = str(state.get("sha256") or "").lower()
    if expected_sha and state_sha and state_sha != expected_sha:
        return None
    return base, done


def _parse_content_range(header: str) -> Optional[tuple[int, int, Optional[int]]]:
    """解析 HTTP Content-Range 头，返回 (start, end, total)，无法解析时返回 None。"""
    match = re.fullmatch(r"bytes\s+(\d+)-(\d+)/(\d+|\*)", (header or "").strip())
    if not match:
        return None
    start = int(match.group(1))
    end = int(match.group(2))
    total = None if match.group(3) == "*" else int(match.group(3))
    return start, end, total


def probe_source(url: str, timeout: float = 12.0) -> dict[str, Any]:
    """用 Range 0-0 探测源是否可用、是否支持 Range 及总大小。"""
    req = urllib.request.Request(
        url, headers={"Range": "bytes=0-0", "User-Agent": USER_AGENT}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = resp.status
            content_range = resp.headers.get("Content-Range") or ""
            total: Optional[int] = None
            if "/" in content_range:
                tail = content_range.rsplit("/", 1)[-1].strip()
                if tail.isdigit():
                    total = int(tail)
            if total is None:
                cl = resp.headers.get("Content-Length") or ""
                if cl.isdigit():
                    total = int(cl)
            try:
                resp.read(1)
            except Exception:  # noqa: BLE001
                pass
            return {
                "ok": status in (200, 206),
                "status": status,
                "total": total,
                "supportsRange": status == 206,
                "error": "",
            }
    except urllib.error.HTTPError as exc:
        info = {"ok": False, "status": exc.code, "total": None, "supportsRange": False, "error": str(exc)}
        exc.close()
        return info
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "status": 0, "total": None, "supportsRange": False, "error": str(exc)}


def select_source(entry: dict[str, Any]) -> tuple[Optional[dict[str, Any]], list[str]]:
    """按优先级探测源，返回第一个大小匹配且支持 Range 的源；否则返回报错明细。"""
    errors: list[str] = []
    expected = int(entry.get("sizeBytes") or 0)
    for src in entry.get("sources", []):
        url = src["url"]
        timeout = 4.0 if "huggingface.co" in url else 12.0
        res = probe_source(url, timeout=timeout)
        total = res.get("total")
        if res["ok"] and res["supportsRange"] and total:
            if entry.get("exactSize") and expected and int(total) != expected:
                errors.append(f"{src['name']}: 大小不符(远端 {total} != 预期 {expected})")
                continue
            return {"name": src["name"], "url": url, "total": int(total), "supportsRange": True}, errors
        if res["ok"] and res.get("total") and not res["supportsRange"] and (not expected or int(res["total"]) == expected):
            return {"name": src["name"], "url": url, "total": int(res["total"]), "supportsRange": False}, errors
        errors.append(f"{src['name']}: HTTP {res.get('status')} {res.get('error', '')}".strip())
    return None, errors


def sha256_file(path: Path, cancel_event: Optional[threading.Event] = None) -> str:
    """流式计算文件 SHA256，可被取消。"""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise CancelledError()
            block = fh.read(8 * 1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def is_valid_safetensors_prefix(path: Path) -> bool:
    """检查文件是否以合法的 safetensors 头开始（用于接管网关遗留 .part）。"""
    try:
        size = path.stat().st_size
        if size < 16:
            return False
        with path.open("rb") as fh:
            head = fh.read(8)
            if len(head) != 8:
                return False
            header_len = int.from_bytes(head, "little")
            if header_len <= 0 or header_len > 64 * 1024 * 1024 or 8 + header_len > size:
                return False
            raw = fh.read(header_len)
            json.loads(raw.decode("utf-8"))
            return True
    except Exception:  # noqa: BLE001
        return False


def _download_range(
    url: str,
    fh: Any,
    start: int,
    end: int,
    cancel_event: threading.Event,
    on_bytes: Callable[[int], None],
    stop_event: Optional[threading.Event] = None,
    expected_total: Optional[int] = None,
) -> None:
    """下载单个字节区间并写入预分配文件的对应偏移（含 Content-Range 校验与重试）。"""
    expected = end - start + 1
    last_error: Optional[Exception] = None
    for attempt in range(5):
        if cancel_event.is_set():
            raise CancelledError()
        if stop_event is not None and stop_event.is_set():
            raise RuntimeError("下载被中止")
        written = 0
        try:
            req = urllib.request.Request(
                url,
                headers={"Range": f"bytes={start}-{end}", "User-Agent": USER_AGENT},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                if resp.status != 206:
                    raise RuntimeError(f"源未按 Range 返回 206（实际 {resp.status}）")
                parsed = _parse_content_range(resp.headers.get("Content-Range") or "")
                if parsed is None:
                    raise RuntimeError(
                        f"源返回了非法的 Content-Range：{resp.headers.get('Content-Range') or '缺少'}"
                    )
                range_start, range_end, range_total = parsed
                if range_start != start or range_end != end:
                    raise RuntimeError(
                        f"源返回的分片范围不符：期望 {start}-{end}，实际 {range_start}-{range_end}"
                    )
                if expected_total is not None and range_total is not None and range_total != expected_total:
                    raise RuntimeError(f"源返回的文件总大小不符：{range_total} != {expected_total}")
                while written < expected:
                    if cancel_event.is_set():
                        raise CancelledError()
                    if stop_event is not None and stop_event.is_set():
                        raise RuntimeError("下载被中止")
                    block = resp.read(min(256 * 1024, expected - written))
                    if not block:
                        break
                    fh.seek(start + written)
                    fh.write(block)
                    written += len(block)
                    on_bytes(len(block))
            if written != expected:
                raise RuntimeError(f"分片不完整 {written}/{expected}")
            return
        except CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if written:
                on_bytes(-written)
            if cancel_event.is_set():
                raise CancelledError() from exc
            if attempt < 4:
                time.sleep(min(2 ** attempt, 8))
    raise RuntimeError(f"分片 {start}-{end} 下载失败：{last_error}")


def _download_plain(
    url: str,
    fh: Any,
    cancel_event: threading.Event,
    on_bytes: Callable[[int], None],
    stop_event: threading.Event,
    expected_total: Optional[int] = None,
) -> None:
    """不支持 Range 的源：从头顺序流式下载，校验总字节数并支持重试。"""
    last_error: Optional[Exception] = None
    for attempt in range(5):
        if cancel_event.is_set():
            raise CancelledError()
        if stop_event.is_set():
            raise RuntimeError("下载被中止")
        written = 0
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=30) as resp:
                if resp.status not in (200, 206):
                    raise RuntimeError(f"源返回异常状态码 {resp.status}")
                fh.seek(0)
                while True:
                    if cancel_event.is_set():
                        raise CancelledError()
                    if stop_event.is_set():
                        raise RuntimeError("下载被中止")
                    block = resp.read(256 * 1024)
                    if not block:
                        break
                    fh.write(block)
                    written += len(block)
                    on_bytes(len(block))
            if expected_total is not None and written != expected_total:
                raise RuntimeError(f"顺序下载不完整：{written}/{expected_total}")
            return
        except CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if written:
                on_bytes(-written)
            if cancel_event.is_set():
                raise CancelledError() from exc
            if attempt < 4:
                time.sleep(min(2 ** attempt, 8))
    raise RuntimeError(f"顺序下载失败：{last_error}")


class BatchManager:
    """下载批次管理器：负责进度、状态、取消与并发控制。"""

    def __init__(self, config: dict[str, Any], catalog: dict[str, dict[str, Any]], models_root: Path):
        self.config = config
        self.catalog = catalog
        self.models_root = models_root
        self.lock = threading.RLock()
        self.cancel_event = threading.Event()
        self.batch: Optional[dict[str, Any]] = None
        self.thread: Optional[threading.Thread] = None
        self.history: deque[tuple[float, int]] = deque(maxlen=120)
        self._last_progress_push = 0.0

    # ---------- 对外接口 ----------

    def start(self, files: list[str]) -> dict[str, Any]:
        """创建并启动下载批次，立即返回批次快照。"""
        with self.lock:
            if self.batch and self.batch["status"] in ("queued", "running"):
                raise BatchBusyError("已有下载任务进行中，请先取消或等待完成")
            if not files:
                raise ValueError("未选择要下载的文件")
            files = list(dict.fromkeys(files))
            unknown = [f for f in files if f not in self.catalog]
            if unknown:
                # assets/ 可热更新：清单变了但引擎没重启时，先按磁盘上的最新清单补齐
                self.catalog.update(build_catalog(self.models_root))
                unknown = [f for f in files if f not in self.catalog]
            if unknown:
                raise ValueError(f"未知文件：{', '.join(unknown[:3])}")
            entries = [self.catalog[f] for f in files]
            items = []
            already_done = 0
            for entry in entries:
                done_now = is_installed(entry)
                size_now = int(entry.get("sizeBytes") or 0)
                if done_now:
                    already_done += size_now
                items.append(
                    {
                        "file": entry["file"],
                        "label": entry["label"],
                        "target": str(entry["target"]),
                        "sizeBytes": size_now,
                        "downloadedBytes": size_now if done_now else 0,
                        "status": "completed" if done_now else "pending",
                        "url": (entry.get("sources") or [{}])[0].get("url", ""),
                        "error": "",
                        "_entry": entry,
                    }
                )
            pending_items = [it for it in items if it["status"] != "completed"]
            remaining = sum(int(it["sizeBytes"]) for it in pending_items)
            free = _disk_free_bytes(self.models_root)
            if free is not None and remaining and free < remaining + int(self.config.get("reserveBytes", 0)):
                raise ValueError(
                    f"磁盘空间不足：需要 {remaining / 2**30:.1f} GB + 预留 "
                    f"{int(self.config.get('reserveBytes', 0)) / 2**30:.1f} GB，可用 {free / 2**30:.1f} GB"
                )
            batch_id = "fast_" + uuid.uuid4().hex[:8]
            now = time.time()
            self.cancel_event = threading.Event()
            self.history = deque(maxlen=120)
            self._last_progress_push = now
            self.batch = {
                "id": batch_id,
                "status": "queued",
                "createdAt": now,
                "startedAt": None,
                "finishedAt": None,
                "totalBytes": sum(int(it["sizeBytes"]) for it in items),
                "downloadedBytes": already_done,
                "speedBps": 0,
                "current": "",
                "error": "",
                "items": items,
            }
            self.thread = threading.Thread(target=self._run, args=(batch_id,), daemon=True)
            self.thread.start()
            return self.snapshot()

    def current(self) -> Optional[dict[str, Any]]:
        """返回当前或最近一次批次快照。"""
        with self.lock:
            return self._snapshot_locked() if self.batch else None

    def cancel(self, batch_id: Optional[str] = None) -> bool:
        """请求取消正在运行的批次。"""
        with self.lock:
            if not self.batch or self.batch["status"] not in ("queued", "running"):
                return False
            if batch_id and self.batch["id"] != batch_id:
                return False
            self.cancel_event.set()
            return True

    def snapshot(self) -> dict[str, Any]:
        """线程安全地生成批次公开 JSON。"""
        with self.lock:
            return self._snapshot_locked()

    # ---------- 内部实现 ----------

    def _snapshot_locked(self) -> dict[str, Any]:
        assert self.batch is not None
        now = time.time()
        speed = 0
        if self.history:
            chosen = None
            for ts, bs in self.history:
                if now - ts >= 2.0:
                    chosen = (ts, bs)
            if chosen is None:
                for ts, bs in self.history:
                    if now - ts >= 0.3:
                        chosen = (ts, bs)
                        break
            if chosen is not None:
                dt = now - chosen[0]
                if dt > 0:
                    speed = int(max(0, (self.batch["downloadedBytes"] - chosen[1]) / dt))
        items = []
        for it in self.batch["items"]:
            items.append(
                {
                    "file": it["file"],
                    "label": it["label"],
                    "target": it["target"],
                    "sizeBytes": it["sizeBytes"],
                    "downloadedBytes": it["downloadedBytes"],
                    "status": it["status"],
                    "url": it["url"],
                    "error": it["error"],
                }
            )
        return {
            "id": self.batch["id"],
            "status": self.batch["status"],
            "createdAt": self.batch["createdAt"],
            "startedAt": self.batch["startedAt"],
            "finishedAt": self.batch["finishedAt"],
            "totalBytes": self.batch["totalBytes"],
            "downloadedBytes": self.batch["downloadedBytes"],
            "speedBps": speed,
            "current": self.batch["current"],
            "error": self.batch["error"],
            "items": items,
        }

    def _push_progress(self) -> None:
        """记录进度样本用于计算瞬时速度（调用方需持有锁）。"""
        assert self.batch is not None
        now = time.time()
        if now - self._last_progress_push >= 0.25 or not self.history:
            self.history.append((now, self.batch["downloadedBytes"]))
            self._last_progress_push = now

    def _set_current(self, text: str) -> None:
        with self.lock:
            if self.batch:
                self.batch["current"] = text

    def _run(self, batch_id: str) -> None:
        """后台线程：顺序处理批次内每个文件，单个文件失败不中断其余文件。"""
        with self.lock:
            if not self.batch or self.batch["id"] != batch_id:
                return
            self.batch["status"] = "running"
            self.batch["startedAt"] = time.time()
        failures: list[str] = []
        try:
            while True:
                with self.lock:
                    if not self.batch:
                        return
                    item = next(
                        (it for it in self.batch["items"] if it["status"] == "pending"),
                        None,
                    )
                if item is None:
                    break
                if self.cancel_event.is_set():
                    with self.lock:
                        item["status"] = "cancelled"
                    break
                try:
                    self._process_item(item)
                except CancelledError:
                    with self.lock:
                        item["status"] = "cancelled"
                    break
                except Exception as exc:  # noqa: BLE001
                    log(f"文件 {item['file']} 下载失败: {exc}")
                    with self.lock:
                        item["status"] = "failed"
                        item["error"] = str(exc) or exc.__class__.__name__
                    failures.append(f"{item['file']}：{item['error']}")
            with self.lock:
                if self.cancel_event.is_set():
                    for it in self.batch["items"]:
                        if it["status"] in ("pending", "running"):
                            it["status"] = "cancelled"
                    self.batch["status"] = "cancelled"
                    self.batch["current"] = ""
                elif failures:
                    # 其余文件已尝试过；只有全部成功才算 completed
                    self.batch["status"] = "failed"
                    self.batch["error"] = (
                        failures[0]
                        if len(failures) == 1
                        else f"{len(failures)} 个文件下载失败：" + "；".join(failures[:3])
                    )
                    self.batch["current"] = ""
                else:
                    self.batch["status"] = "completed"
                    self.batch["current"] = ""
                self.batch["finishedAt"] = time.time()
        except Exception as exc:  # noqa: BLE001
            with self.lock:
                if self.batch:
                    self.batch["status"] = "failed"
                    self.batch["error"] = str(exc)
                    self.batch["finishedAt"] = time.time()
                    for it in self.batch["items"]:
                        if it["status"] in ("pending", "running"):
                            it["status"] = "cancelled"

    def _process_item(self, item: dict[str, Any]) -> None:
        """处理单个文件：已安装跳过 -> 找源 -> 本地复用 -> 断点/多连接下载 -> 校验落盘。"""
        entry = item["_entry"]
        if is_installed(entry):
            with self.lock:
                item["status"] = "completed"
                item["downloadedBytes"] = item["sizeBytes"]
            return
        with self.lock:
            item["status"] = "running"
            item["error"] = ""
        log(f"开始处理 {entry['file']} ({entry['label']})")

        # 1) 本机已有模型复用（大小 + SHA256 完全一致），离线也可用
        if self._try_reuse_local(item, entry):
            return

        source, errors = select_source(entry)
        if source is None:
            raise RuntimeError(
                f"没有可用下载源（{entry['file']}）：" + ("; ".join(errors) if errors else "未登记源")
            )
        total = int(source["total"])
        with self.lock:
            item["url"] = source["url"]
            if not item["sizeBytes"]:
                item["sizeBytes"] = total
                self.batch["totalBytes"] += total

        final: Path = entry["target"]
        final.parent.mkdir(parents=True, exist_ok=True)
        part = Path(str(final) + ".fastpart")
        state_path = Path(str(final) + ".fastpart.json")

        # 2) 读取或初始化断点状态
        base = 0
        done: set[int] = set()
        seg_size = int(self.config["segmentMb"]) * 1024 * 1024
        if part.exists() and state_path.exists():
            resume = read_resume_state(
                load_json(state_path, None), entry, total, part.stat().st_size
            )
            if resume is not None:
                base, done = resume
                log(f"断点续传 {entry['file']}: 已完成 {len(done)} 片，起点 {base}")
            else:
                log(f"丢弃与当前源不匹配的断点状态：{entry['file']}")
                try:
                    part.unlink()
                    state_path.unlink()
                except OSError:
                    pass
        if not part.exists():
            imported = False
            gw_part = Path(str(final) + ".part")
            if gw_part.exists():
                psize = gw_part.stat().st_size
                if 0 < psize <= total and is_valid_safetensors_prefix(gw_part):
                    try:
                        os.replace(gw_part, part)
                        base = psize
                        imported = True
                        log(f"接管遗留 .part 前缀 {entry['file']}: {psize} 字节")
                    except OSError:
                        base = 0
                else:
                    log(f"忽略无法续传的 .part: {gw_part.name} ({psize} 字节)")
            if imported:
                if part.stat().st_size != total:
                    with part.open("r+b") as fh:
                        fh.truncate(total)
            else:
                with part.open("wb") as fh:
                    fh.truncate(total)
            done = set()
        elif part.stat().st_size != total:
            with part.open("r+b") as fh:
                fh.truncate(total)

        seg_count = int(math.ceil(max(0, total - base) / seg_size)) if total > base else 0
        done = {idx for idx in done if 0 <= idx < seg_count}

        def _done_bytes(indices: set[int]) -> int:
            return sum(
                max(0, min(total, base + (idx + 1) * seg_size) - (base + idx * seg_size))
                for idx in indices
            )

        already = min(total, base + _done_bytes(done))
        with self.lock:
            item["downloadedBytes"] = already
            self.batch["downloadedBytes"] += already

        def add_bytes(delta: int) -> None:
            with self.lock:
                item["downloadedBytes"] = max(0, min(total, item["downloadedBytes"] + delta))
                self.batch["downloadedBytes"] = max(0, self.batch["downloadedBytes"] + delta)
                self._push_progress()

        state_lock = threading.Lock()
        last_save = [0.0]

        def mark_done(idx: int) -> None:
            with state_lock:
                done.add(idx)

        def save_state(force: bool = False) -> None:
            with state_lock:
                now = time.time()
                if not force and now - last_save[0] < 1.0:
                    return
                last_save[0] = now
                payload = {
                    "version": 1,
                    "file": entry["file"],
                    "total": total,
                    "base": base,
                    "done": sorted(done),
                    "sha256": str(entry.get("sha256") or ""),
                    "updatedAt": now,
                }
                tmp = Path(f"{state_path}.{threading.get_ident()}.tmp")
                try:
                    tmp.write_text(json.dumps(payload), encoding="utf-8")
                    os.replace(tmp, state_path)
                except OSError:
                    try:
                        tmp.unlink()
                    except OSError:
                        pass

        # 3) 执行下载
        if source["supportsRange"]:
            connections = int(self.config["connections"])
            if "hf-mirror.com" in source["url"] or "huggingface.co" in source["url"]:
                connections = int(self.config["hfConnections"])
            self._download_segmented(
                item, entry, source, total, base, done, seg_size, connections,
                add_bytes, save_state, mark_done
            )
        else:
            # 不支持 Range 的源：只能顺序下载，从头覆盖
            for stale in state_path.parent.glob(state_path.name + "*.tmp"):
                try:
                    stale.unlink()
                except OSError:
                    pass
            try:
                state_path.unlink()
            except OSError:
                pass
            with self.lock:
                delta0 = -item["downloadedBytes"]
                item["downloadedBytes"] = 0
                self.batch["downloadedBytes"] = max(0, self.batch["downloadedBytes"] + delta0)
            with part.open("r+b") as fh:
                _download_plain(
                    source["url"], fh, self.cancel_event, add_bytes, threading.Event(), total
                )

        if self.cancel_event.is_set():
            save_state(force=True)
            raise CancelledError()

        # 4) 校验与落盘
        self._set_current(f"正在校验 {entry['file']}")
        actual_size = part.stat().st_size
        if actual_size != total:
            _cleanup_download_aux(final)
            raise RuntimeError(f"文件大小不符：{actual_size} != {total}")
        if entry.get("sha256"):
            digest = sha256_file(part, self.cancel_event)
            if digest.lower() != entry["sha256"].lower():
                log(f"校验失败，清理临时文件：{entry['file']} ({digest} != {entry['sha256']})")
                _cleanup_download_aux(final)
                raise RuntimeError(f"SHA256 校验失败：{digest} != {entry['sha256']}")
        os.replace(part, final)
        _cleanup_download_aux(final)
        with self.lock:
            item["downloadedBytes"] = total
            item["status"] = "completed"
        log(f"完成 {entry['file']} ({total} 字节)")

    def _download_segmented(
        self,
        item: dict[str, Any],
        entry: dict[str, Any],
        source: dict[str, Any],
        total: int,
        base: int,
        done: set[int],
        seg_size: int,
        connections: int,
        add_bytes: Callable[[int], None],
        save_state: Callable[..., None],
        mark_done: Callable[[int], None],
    ) -> None:
        """多连接分片下载剩余区间。"""
        final: Path = entry["target"]
        part = Path(str(final) + ".fastpart")
        remaining = total - base
        seg_count = int(math.ceil(remaining / seg_size)) if remaining > 0 else 0
        pending = [idx for idx in range(seg_count) if idx not in done]
        if not pending:
            return
        work: queue.Queue[int] = queue.Queue()
        for idx in pending:
            work.put(idx)
        stop_event = threading.Event()
        error_holder: list[str] = []
        lock = threading.Lock()
        label = entry["label"]

        def worker() -> None:
            fh = part.open("r+b")
            try:
                while not self.cancel_event.is_set() and not stop_event.is_set():
                    try:
                        idx = work.get_nowait()
                    except queue.Empty:
                        break
                    start = base + idx * seg_size
                    end = min(total - 1, start + seg_size - 1)

                    def on_bytes(delta: int, _idx: int = idx) -> None:
                        add_bytes(delta)
                        with self.lock:
                            got = item["downloadedBytes"]
                        pct = int(got * 100 / total) if total else 0
                        self._set_current(f"{label} 正在下载 {pct}%")

                    try:
                        _download_range(
                            source["url"], fh, start, end, self.cancel_event, on_bytes,
                            stop_event, total,
                        )
                        mark_done(idx)
                        save_state()
                    except CancelledError:
                        break
                    except Exception as exc:  # noqa: BLE001
                        with lock:
                            error_holder.append(str(exc))
                        stop_event.set()
                        break
            finally:
                fh.close()

        threads = [threading.Thread(target=worker, daemon=True) for _ in range(max(1, min(connections, len(pending))))]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        if self.cancel_event.is_set():
            save_state(force=True)
            raise CancelledError()
        if error_holder:
            save_state(force=True)
            raise RuntimeError(error_holder[0])
        if len(done) < seg_count:
            save_state(force=True)
            raise RuntimeError(f"下载未完成：{len(done)}/{seg_count} 片")
        save_state(force=True)

    def _try_reuse_local(self, item: dict[str, Any], entry: dict[str, Any]) -> bool:
        """从本机已有模型目录复用（要求大小与 SHA256 完全一致）。"""
        expected_sha = str(entry.get("sha256") or "")
        expected_size = int(entry.get("sizeBytes") or 0)
        if not expected_sha or not expected_size or not entry.get("exactSize"):
            return False
        for root in self.config.get("reuseRoots", []):
            candidate = Path(root) / entry["dir"] / entry["file"]
            try:
                if not candidate.is_file() or candidate.stat().st_size != expected_size:
                    continue
            except OSError:
                continue
            self._set_current(f"校验本机已有模型 {entry['file']}")
            if sha256_file(candidate, self.cancel_event).lower() != expected_sha.lower():
                log(f"本机文件 SHA256 不一致，不复用：{candidate}")
                continue
            self._set_current(f"从本机已有模型复制 {entry['file']}")
            final: Path = entry["target"]
            final.parent.mkdir(parents=True, exist_ok=True)
            reuse_tmp = Path(str(final) + ".fastpart.reuse")
            copied = 0
            try:
                with candidate.open("rb") as src, reuse_tmp.open("wb") as dst:
                    while True:
                        if self.cancel_event.is_set():
                            raise CancelledError()
                        block = src.read(8 * 1024 * 1024)
                        if not block:
                            break
                        dst.write(block)
                        copied += len(block)
                        with self.lock:
                            item["downloadedBytes"] = copied
                            self.batch["downloadedBytes"] += len(block)
                            self._push_progress()
                        pct = int(copied * 100 / expected_size) if expected_size else 0
                        self._set_current(f"{entry['label']} 正在从本机复制 {pct}%")
                if copied != expected_size:
                    raise RuntimeError(f"本机模型复制不完整：{copied} != {expected_size}")
                os.replace(reuse_tmp, final)
            except Exception:
                try:
                    if reuse_tmp.exists():
                        reuse_tmp.unlink()
                except OSError:
                    pass
                raise
            _cleanup_download_aux(final)
            with self.lock:
                item["downloadedBytes"] = expected_size
                item["status"] = "completed"
            log(f"复用本机模型完成：{candidate} -> {final}")
            return True
        return False


# ==============================================================================
# HTTP 服务：接管前端模型下载接口
# ==============================================================================
def _is_allowed_origin(origin: str) -> bool:
    """只接受本机回环网关页面的跨域来源（以及无 Origin 的本机客户端）。

    "null" 来源（file:// 页面、sandbox 化 iframe）一律拒绝：任意网页都能用
    sandbox iframe 伪造该来源访问 127.0.0.1，不能当成本机可信来源。
    """
    try:
        parsed = urllib.parse.urlsplit(origin)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and parsed.hostname in ("127.0.0.1", "localhost", "::1")


class FastEngineServer(ThreadingHTTPServer):
    """携带引擎状态的 HTTP 服务（Windows 下禁用端口复用防止双实例同时监听）。"""

    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def __init__(self, server_address: tuple[str, int], manager: BatchManager):
        super().__init__(server_address, FastEngineHandler)
        self.manager = manager


class FastEngineHandler(BaseHTTPRequestHandler):
    """处理 /api/fast/health 与 /api/models/downloads*。"""

    server: FastEngineServer

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        """记录请求日志；前端轮询接口不写，否则 2MB 日志会被每秒一次的轮询刷掉。"""
        if self.command == "GET" and self._is_poll_path():
            return
        log("http " + (fmt % args))

    def _is_poll_path(self) -> bool:
        path = (self.path or "").split("?", 1)[0]
        return path == "/api/fast/health" or path.startswith("/api/models/downloads")

    def _send_cors(self) -> None:
        origin = self.headers.get("Origin")
        if not origin or not _is_allowed_origin(origin):
            return
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Headers", "content-type,x-fast-engine")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")

    def _check_origin(self) -> bool:
        origin = self.headers.get("Origin")
        if origin and not _is_allowed_origin(origin):
            self._send_error_json(403, "不允许的跨域来源")
            return False
        return True

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._send_cors()
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, status: int, message: str) -> None:
        log(f"http {status} {self.command} {self.path}：{message}")
        self._send_json(status, {"error": {"message": message}})

    def _check_header(self) -> bool:
        if self.headers.get("X-Fast-Engine") != "1":
            self._send_error_json(403, "缺少 X-Fast-Engine 请求头")
            return False
        return True

    def do_OPTIONS(self) -> None:  # noqa: N802
        if not self._check_origin():
            return
        self.send_response(204)
        self._send_cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        if not self._check_origin() or not self._check_header():
            return
        path = self.path.split("?", 1)[0]
        manager = self.server.manager
        if path == "/api/fast/health":
            self._send_json(
                200,
                {
                    "ok": True,
                    "engine": ENGINE_NAME,
                    "version": "1.0",
                    "modelsRoot": str(manager.models_root),
                    "catalogSize": len(manager.catalog),
                },
            )
            return
        if path == "/api/models/downloads/current":
            self._send_json(200, {"batch": manager.current()})
            return
        if path.startswith("/api/models/downloads/"):
            batch_id = path[len("/api/models/downloads/"):].strip("/")
            batch = manager.current()
            if batch and batch["id"] == batch_id:
                self._send_json(200, batch)
            else:
                self._send_error_json(404, "找不到下载任务")
            return
        self._send_error_json(404, "接口不存在")

    def do_POST(self) -> None:  # noqa: N802
        if not self._check_origin() or not self._check_header():
            return
        path = self.path.split("?", 1)[0]
        manager = self.server.manager
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self._send_error_json(400, "Content-Length 非法")
            return
        if length < 0 or length > 1024 * 1024:
            self._send_error_json(413 if length > 1024 * 1024 else 400, "请求体过大或长度非法")
            return
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except Exception:  # noqa: BLE001
            self._send_error_json(400, "请求体不是合法 JSON")
            return

        if path == "/api/models/downloads":
            files = body.get("files") if isinstance(body, dict) else None
            if not isinstance(files, list) or not all(isinstance(x, str) for x in files):
                self._send_error_json(400, "files 必须是字符串数组")
                return
            try:
                batch = manager.start(files)
            except BatchBusyError as exc:
                self._send_error_json(409, str(exc))
                return
            except ValueError as exc:
                self._send_error_json(400, str(exc))
                return
            except Exception as exc:  # noqa: BLE001
                log(f"启动下载失败: {exc}")
                self._send_error_json(500, f"启动下载失败：{exc}")
                return
            self._send_json(200, batch)
            return

        if path.startswith("/api/models/downloads/") and path.endswith("/cancel"):
            batch_id = path[len("/api/models/downloads/"): -len("/cancel")].strip("/")
            ok = manager.cancel(batch_id)
            if ok:
                self._send_json(200, {"ok": True})
            else:
                self._send_error_json(404, "找不到进行中的下载任务")
            return

        self._send_error_json(404, "接口不存在")


def run_server(config: dict[str, Any], catalog: dict[str, dict[str, Any]], models_root: Path) -> int:
    """启动本地 HTTP 服务并阻塞运行。"""
    manager = BatchManager(config, catalog, models_root)
    host = str(config.get("host") or "127.0.0.1")
    port = int(config.get("port") or 7417)
    try:
        server = FastEngineServer((host, port), manager)
    except OSError as exc:
        log(f"无法监听 {host}:{port}：{exc}", echo=True)
        return 1
    log(f"{ENGINE_NAME} 已启动 http://{host}:{port} models={models_root}", echo=True)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def run_cli(config: dict[str, Any], catalog: dict[str, dict[str, Any]], models_root: Path, args: argparse.Namespace) -> int:
    """命令行模式：列出缺失项或下载指定文件并打印进度。"""
    if args.list:
        print(f"模型目录：{models_root}")
        missing = [e for e in catalog.values() if not is_installed(e)]
        installed = [e for e in catalog.values() if is_installed(e)]
        print(f"已安装 {len(installed)} 个，缺失 {len(missing)} 个：")
        for entry in sorted(missing, key=lambda x: x["file"]):
            sources = ",".join(s["name"] for s in entry.get("sources", [])) or "无源"
            size = entry.get("sizeBytes") or 0
            print(f"  [缺失] {entry['file']:<70} {size / 2**30:6.2f} GB  源: {sources}")
        return 0

    files: list[str]
    if args.files:
        files = [x.strip() for x in args.files.split(",") if x.strip()]
    elif args.all_missing:
        files = [e["file"] for e in catalog.values() if not is_installed(e) and e.get("sources")]
    else:
        print("请指定 --serve / --list / --files / --all-missing")
        return 2

    manager = BatchManager(config, catalog, models_root)
    try:
        manager.start(files)
    except ValueError as exc:
        print(f"启动失败：{exc}", file=sys.stderr)
        return 2
    last_status = ""
    while True:
        snap = manager.snapshot()
        if snap["status"] in ("completed", "failed", "cancelled"):
            print(
                f"\n[{snap['status']}] 下载 {snap['downloadedBytes'] / 2**30:.2f} / "
                f"{snap['totalBytes'] / 2**30:.2f} GB"
            )
            for it in snap["items"]:
                if it["status"] == "failed":
                    print(f"  失败：{it['file']}：{it['error']}")
            return 0 if snap["status"] == "completed" else 1
        line = (
            f"{snap['current'] or '准备中'} | {snap['downloadedBytes'] / 2**20:.0f} / "
            f"{snap['totalBytes'] / 2**20:.0f} MB | {snap['speedBps'] / 2**20:.2f} MB/s"
        )
        if line != last_status:
            print(line, flush=True)
            last_status = line
        time.sleep(1.0)


def main() -> int:
    """解析参数并进入服务或 CLI 模式。"""
    parser = argparse.ArgumentParser(description=ENGINE_NAME)
    parser.add_argument("--serve", action="store_true", help="启动本地 HTTP 服务")
    parser.add_argument("--list", action="store_true", help="列出缺失/已安装模型")
    parser.add_argument("--files", default="", help="逗号分隔的要下载文件名")
    parser.add_argument("--all-missing", action="store_true", help="下载所有可下载的缺失文件")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    parser.add_argument("--models-root", default=None)
    parser.add_argument("--connections", type=int, default=None)
    args = parser.parse_args()

    config = load_config(Path(args.config))
    if args.connections:
        config["connections"] = max(1, min(32, args.connections))
    models_root = resolve_models_root(args.models_root, config)
    catalog = build_catalog(models_root)
    log(f"目录加载完成：{len(catalog)} 项，模型根目录 {models_root}")

    if args.serve:
        return run_server(config, catalog, models_root)
    return run_cli(config, catalog, models_root, args)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
