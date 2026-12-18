# TelaCanvas 加速下载组件（可选）

面向 TelaCanvas 0.0.4（Windows）的外置下载加速组件：不改动 `TelaCanvas.exe`，通过本机 `127.0.0.1:7417` 接管应用内「设置 → 模型下载」接口；未安装、未启动或缺少 Python 3 时，应用自动回退到原生 Go 下载引擎。

## 特性

- **ModelScope 多连接分片**：优先国内 ModelScope 直链，默认 8 连接（`hf-mirror` 默认 16），支持 `Range` 校验与失败重试；实测 25–30 MB/s（原生单连接约 1.8 MB/s）。
- **断点续传与进度恢复**：分片完成状态原子写入 `.fastpart.json`，取消/重启后从已完成分片继续；可接管原生引擎遗留的合法 `.part` 前缀。
- **下载后校验**：核对文件大小与 `MODELS.json` 中的 SHA256，校验失败会清理临时文件，重试不会卡在坏状态。
- **本地复用**：`reuseRoots` 中大小与 SHA256 完全一致的同名模型直接复制，不重复下载（默认关闭）。
- **安全收口**：仅监听 `127.0.0.1`，跨域只允许本机回环来源；Windows 下禁用端口复用，重复启动脚本会直接复用已有实例。

## 目录内容

```
engine/fast_engine.py        加速引擎（纯标准库，HTTP 服务 + CLI）
engine/config.json           引擎配置
engine/verify_sources.py     校验并写入 ModelScope urlOverride
engine/test_fast_engine.py   离线单元测试（13 项）
engine/start-fast-engine.cmd Windows 启动脚本（最小化后台启动）
web/fast-engine.js           前端接管脚本（探测 7417 成功后接管下载接口）
```

## 接入已安装的 TelaCanvas

以下操作均在 `<TeleCanvas 安装目录>` 下执行；升级前建议先备份 `web/index.html` 与 `assets/models-registry.json`。

1. 把本目录的 `engine/` 复制到安装目录的 `engine/`。
2. 把 `web/fast-engine.js` 复制到安装目录的 `web/`，并在 `web/index.html` 的 module 脚本之前加入：

   ```html
   <script src="/fast-engine.js"></script>
   ```

3. 在安装目录运行源校验，写入 ModelScope 直链（需要联网；`--dry-run` 只校验不写）：

   ```bat
   python engine\verify_sources.py
   ```

   校验通过后会把 `urlOverride` 写入 `assets/models-registry.json`，原生 Go 引擎回退路径也会生效。
4. 让启动脚本在启动网关前拉起加速引擎。在 `start-gateway-local.bat`、`start-gateway.bat` 中 `TelaCanvas.exe` 那一行之前加入：

   ```bat
   if exist "%~dp0engine\start-fast-engine.cmd" call "%~dp0engine\start-fast-engine.cmd"
   ```

   也可手动启动：`python engine\fast_engine.py --serve`（后台监听 `127.0.0.1:7417`）。
5. 打开应用进入「设置 → 模型下载」，状态文案显示「加速引擎（ModelScope 多线程）」即生效；停止加速引擎或未安装 Python 时自动回退「Go 原生」。

## 配置（`engine/config.json`）

```json
{
  "host": "127.0.0.1",
  "port": 7417,
  "connections": 8,
  "segmentMb": 8,
  "hfConnections": 16,
  "reserveBytes": 1073741824,
  "reuseRoots": []
}
```

- `connections`：ModelScope 单文件并发连接数（1–32，默认 8）。
- `hfConnections`：`hf-mirror` / `huggingface.co` 源并发连接数（1–64，默认 16）。
- `segmentMb`：单个分片大小（MB，默认 8）。
- `reserveBytes`：开始下载前要求保留的磁盘余量，默认 1 GB。
- `reuseRoots`：本地可复用模型根目录列表（默认空）。目录结构与 TelaCanvas `models/` 一致（含 `diffusion_models/`、`text_encoders/`、`vae/`、`loras/` 等子目录），例如填入 ComfyUI 的 `models` 目录后，同名且大小、SHA256 完全一致的文件会直接复制到目标目录。不同校准版本的近似文件不会复用。

## 命令行与验证

```bat
python engine\fast_engine.py --list               :: 列出已安装 / 缺失文件
python engine\fast_engine.py --files a.safetensors,b.safetensors
python engine\fast_engine.py --all-missing        :: 下载全部有源的缺失文件
python engine\verify_sources.py --dry-run         :: 只校验 ModelScope 源
python -m unittest discover -s engine -p "test_fast_engine.py" -v
```

单元测试全部使用临时目录与本地伪装源，不访问外网、不触碰真实 `models/`。源校验覆盖 `MODELS.json` 已登记的 ModelScope 镜像，以及 `MODELS.json` 未登记但已在 ModelScope 上找到的逐字节镜像（`AntaresX/minimax-h3-tela-dit` 的 INT4 底模、Qwen3-VL INT4、AnyFlow2 LoRA，以及 Qwen-Image 2.1 相关 3 个文件），最终以返回 206 且文件总大小完全匹配为准。

常用诊断：

- 健康检查：`curl -H "X-Fast-Engine: 1" http://127.0.0.1:7417/api/fast/health`
- 日志：`engine/fast_engine.log`（超过 2 MB 自动轮转）
- 端口占用：`netstat -ano | findstr ":7417"`

## 回退与卸载

- 临时停用：结束监听 7417 的 Python 进程（或删除启动脚本里的调用行），刷新页面后自动回退原生 Go 引擎。
- 完整移除：删除 `engine/`、`web/fast-engine.js`，恢复 `web/index.html` 与 `assets/models-registry.json` 的备份。

## 说明

- 仅接管前端下载接口，不修改模型文件内容与推理流程；所有文件下载后仍按官方清单做 SHA256 校验。
- ModelScope 上的 `AntaresX/minimax-h3-tela-dit` 为社区逐字节镜像（README 列出与官方 HF 一致的 SHA256），模型许可仍归原发布方所有。
