# -*- coding: utf-8 -*-
"""校验并写入 models-registry.json 的 ModelScope urlOverride。

对 MODELS.json 中登记了 modelscope 镜像的文件，逐个用 Range 探测：
只有返回 206 且总大小与 MODELS.json.sizeBytes 完全一致时才写入 urlOverride。
要求所有源均返回 206 且总大小匹配；有任一失败时退出码为 1。
用法:
    python verify_sources.py            # 校验并写回 assets/models-registry.json
    python verify_sources.py --dry-run  # 只校验不写回
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))
from fast_engine import probe_source  # noqa: E402

BASE_DIR = ENGINE_DIR.parent
MODELS_JSON = BASE_DIR / "MODELS.json"
REGISTRY_JSON = BASE_DIR / "assets" / "models-registry.json"

# MODELS.json 未登记 modelscope 镜像、但国内 ModelScope 已有逐字节镜像的补充来源
MS = "https://modelscope.cn/models"
EXTRA_SOURCES = {
    "minimax-h3-fl2va-int4.safetensors": f"{MS}/AntaresX/minimax-h3-tela-dit/resolve/master/dit/minimax-h3-fl2va-int4.safetensors",
    "minimax-h3-image-int4.safetensors": f"{MS}/AntaresX/minimax-h3-tela-dit/resolve/master/dit/minimax-h3-image-int4.safetensors",
    "minimax-h3-ref2va-int4.safetensors": f"{MS}/AntaresX/minimax-h3-tela-dit/resolve/master/dit/minimax-h3-ref2va-int4.safetensors",
    "viggle-remake-edit-int4.safetensors": f"{MS}/AntaresX/minimax-h3-tela-dit/resolve/master/dit/viggle-remake-edit-int4.safetensors",
    "viggle-remake-swap-int4.safetensors": f"{MS}/AntaresX/minimax-h3-tela-dit/resolve/master/dit/viggle-remake-swap-int4.safetensors",
    "anyflow2_h3_ref2va_33b_4step_bf16.safetensors": f"{MS}/AntaresX/minimax-h3-tela-dit/resolve/master/loras/anyflow2_h3_ref2va_33b_4step_bf16.safetensors",
    "anyflow2_h3_t2va_33b_4step_bf16.safetensors": f"{MS}/AntaresX/minimax-h3-tela-dit/resolve/master/loras/anyflow2_h3_t2va_33b_4step_bf16.safetensors",
    "qwen3vl_32b_minimax_h3_int4.safetensors": f"{MS}/AntaresX/minimax-h3-tela-dit/resolve/master/text_encoders/qwen3vl_32b_minimax_h3_int4.safetensors",
    "qwen_image_2.1_turbo_int8_convrot.safetensors": f"{MS}/Comfy-Org/Qwen-Image-2.1/resolve/master/diffusion_models/qwen_image_2.1_turbo_int8_convrot.safetensors",
    "qwen_image_2.1_vae_bf16.safetensors": f"{MS}/Comfy-Org/Qwen-Image-2.1/resolve/master/vae/qwen_image_2.1_vae_bf16.safetensors",
    "texture_fix_vae_for_qwen_image_2.1_bf16.safetensors": f"{MS}/madebyollin/texture-fix-vae-for-qwen-image-2.1/resolve/master/texture_fix_vae_for_qwen_image_2.1_bf16.safetensors",
}


def main() -> int:
    """主入口：校验后更新注册表并输出明细。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    models_doc = json.loads(MODELS_JSON.read_text(encoding="utf-8"))
    by_file = {f["file"]: f for f in models_doc.get("files", [])}
    registry = json.loads(REGISTRY_JSON.read_text(encoding="utf-8"))
    entries = list(registry.get("sources", [])) + list(registry.get("optional", []))

    targets: list[tuple[dict, str, str, int]] = []
    for entry in entries:
        meta = by_file.get(entry.get("file", ""))
        if not meta:
            continue
        url = (meta.get("urls") or {}).get("modelscope") or EXTRA_SOURCES.get(entry["file"])
        if not url:
            continue
        targets.append((entry, entry["file"], url, int(meta.get("sizeBytes") or 0)))

    unique_urls = sorted({url for _, _, url, _ in targets})
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        probed = list(pool.map(lambda url: probe_source(url, timeout=15.0), unique_urls))
    result_by_url = dict(zip(unique_urls, probed))

    ok_count = 0
    updated = 0
    for entry, name, url, expected in targets:
        res = result_by_url[url]
        size_ok = res.get("total") is not None and int(res["total"]) == expected
        valid = bool(res.get("ok")) and size_ok and res.get("status") == 206
        if valid:
            ok_count += 1
            if entry.get("urlOverride") != url:
                entry["urlOverride"] = url
                updated += 1
            print(f"[OK]   {name}  {expected} bytes")
        else:
            print(
                f"[FAIL] {name}  expected={expected} got={res.get('total')} "
                f"status={res.get('status')} {res.get('error', '')}"
            )

    print(f"\n校验完成：{ok_count}/{len(targets)} 个 ModelScope 源可用，写入/更新 {updated} 条 urlOverride。")
    if not args.dry_run and updated:
        REGISTRY_JSON.write_text(
            json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"已写回 {REGISTRY_JSON}")
    return 0 if ok_count == len(targets) else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
