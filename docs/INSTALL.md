# 安装 TelaCanvas 0.0.4（Windows x64）

> 推荐让 Agent 代做安装；手动步骤在最后。安装包：`TeleCanvas-0.0.4-win64.zip`（含 tela fork 0.5.23 运行时与 ffmpeg，**不含模型**）。
> 新增长视频卡的最短操作流程见 [长视频卡快速上手](https://atomgit.com/Kevin911/tela-canvas/blob/main/docs/43-长视频卡快速上手.md)。

## 一、让 Agent 安装（推荐）

把下面这段发给你的 Agent，把 `<安装目录>` 换成你想要的位置（例如 `D:\Apps\TeleCanvas`）：

```text
请帮我安装 TelaCanvas 0.0.4：
1. 主仓 https://atomgit.com/Kevin911/tela-canvas ，到 Releases 的 v0.0.4 下载 TeleCanvas-0.0.4-win64.zip；
   国内 AtomGit 为主，GitHub 镜像 https://github.com/fufay/tela-canvas 备用。
2. 解压到 <安装目录>，解压后应得到 TeleCanvas 目录（含 TelaCanvas.exe、TelaCanvasPanel.exe、runtime、sidecar、web、assets、licenses、models、启动（本机）.cmd、restart-service.cmd）。
3. 用包内 SHA256SUMS 校验（PowerShell: Get-FileHash 或 certutil -hashfile），确认 zip 的 sha256。
4. 检查 runtime/bin 中存在：tela.exe、tela.dll、cudart64_12.dll、cublas64_12.dll、cublasLt64_12.dll、ffmpeg.exe、ffprobe.exe。
5. 不要自动启动服务、不要设置开机自启；装完把安装路径、校验结果、缺失文件列表告诉我。
```

Agent 需要更多上下文时，让它读本文件与仓库 README。

## 二、手动安装

1. 下载 `TeleCanvas-0.0.4-win64.zip`（Releases → v0.0.4）；
2. 解压到任意目录，建议目录名 `TeleCanvas`，**路径不要含中文/空格**；
3. 双击 `启动（本机）.cmd`：
   - 首次会提示输入访问口令（至少 6 位，记牢；局域网访问需要）；
   - 浏览器自动打开 <http://127.0.0.1:7416>；
4. 需要局域网其他设备访问时，用 `http://<本机IP>:7416`，并放行 Windows 防火墙的 7416 端口；
5. 停止服务：关掉启动窗口，或双击 `stop-gateway.bat`。

## 三、模型（安装包不含）

首次打开画布后，任何预设都会提示缺件。两种下载方式：

1. **应用内**：设置 → 模型下载，按提示勾选缺失文件下载（加速引擎优先 ModelScope 多连接，支持断点续传、进度恢复、取消，并自动复用本机 SHA256 一致的同名模型，可在 `engine/config.json` 的 `reuseRoots` 填入本机 ComfyUI `models` 目录；需本机有 Python 3，无 Python 时自动回退原生 Go 引擎）；
2. **Agent 代下**：把解压目录里的 `MODELS.md` 交给 Agent，让它按清单下载到 `models/` 对应子目录；也可以自己从网盘/夸克拷贝。

### 加速引擎参数（`engine/config.json`，可选）

| 键 | 默认 | 说明 |
|---|---|---|
| `host` / `port` | `127.0.0.1` / `7417` | 只监听回环地址；前端接管脚本按这个地址探活 |
| `connections` | `8` | ModelScope 等多连接的并发分片数（1–32） |
| `hfConnections` | `16` | hf-mirror / huggingface 源的并发分片数（1–64） |
| `segmentMb` | `8` | 每个分片大小（MB），越大越省请求、重试代价越高 |
| `reserveBytes` | `1073741824` | 开始下载前要保留的磁盘余量（字节） |
| `reuseRoots` | `[]` | 本机已有模型目录，大小 + SHA256 完全一致才复制复用 |

模型目录的判定顺序：`--models-root` 参数 > `data/settings/settings.json` 里的模型目录 > 环境变量 `TELA_CANVAS_TELA_MODELS`（`start-gateway*.bat` 会按 `--tela-models` 写入）> 程序目录 `models/`。改完配置需重启加速引擎（`stop-service.cmd` 后重新启动，或重启 TelaCanvas）。

模型目录结构：

```
models/
  diffusion_models/   主模型（H3/Ref2VA/Image/超分主模型）
  text_encoders/      文本编码器 + tokenizer
  vae/                视频 / 图像 / 音频 VAE、Flash VAE、EMA VAE
  loras/              LoRA / 加速器
  latent_upscale_models/（可选）
  model_patches/      （可选，ControlNet）
```

磁盘紧张时可在 设置 → 偏好设置 → **模型目录** 指向外置 SSD，保存后网关与 sidecar 会自动重启。

## 四、目录说明

```
TeleCanvas/
  TelaCanvas.exe        网关（内嵌 Web UI、预设、提示词模板）
  TelaCanvasPanel.exe   Windows 管理面板（窗口/托盘；启停、日志、启动设置）
  web/                  外置前端资源（fast-engine.js 为加速引擎接管脚本）
  assets/               预设/能力/模型清单/提示词模板（可热更新）
  engine/               加速下载引擎（fast_engine.py、config.json、verify_sources.py、启动脚本）
  start-gateway.bat     启动（可改端口/口令）
  stop-gateway.bat      停止
  restart-service.cmd   重启网关和 sidecar（改了需重启的开关后运行）
  启动（本机）.cmd      打开浏览器 + 本机模式启动
  启动（局域网）.cmd    打开浏览器 + 局域网模式启动
  runtime/bin           tela 引擎、CUDA 运行库、ffmpeg/ffprobe
  runtime/assets        tokenizer 等运行时资源
  runtime/presets       tela 引擎预设
  sidecar/              tela-sidecar.exe
  licenses/             第三方许可
  models/               模型（自行下载）
  data/                 首次启动自动创建：预设、设置、资产、音色库、任务
  logs/                 网关日志
```

## 五、常见问题

| 现象 | 处理 |
|---|---|
| 启动窗口一闪而过 | 用命令行在安装目录运行 `TelaCanvas.exe --help` 看报错；常见是端口 7416 被占用 |
| 打开页面提示要口令 | 输入启动窗口里设置的口令；忘记就重设：关闭网关，删除 `data/session*` 相关文件或重新设置环境变量 `TELA_CANVAS_PASSCODE` 后重启 |
| 提示缺少 tela.dll / cudart | 确认 `runtime/bin` 完整（zip 没解压全，或被杀软隔离） |
| 找不到 ffmpeg | 确认 `runtime/bin/ffmpeg.exe` 存在；或启动时加 `--ffmpeg "<路径>"` |
| 显存不足（OOM） | 降低分辨率/帧数；INT8 换 INT4 预设；关掉其他占显存程序 |
| 模型下载很慢 | 确认 7417 加速引擎已启动（`engine\start-fast-engine.cmd`，或使用 `启动（本机）.cmd`/`start-gateway-local.bat` 自动拉起），模型下载页应显示「加速引擎（ModelScope 多线程）」；仍慢可检查是否缺少 Python 或该文件无 ModelScope 镜像（自动回退 hf-mirror 多连接，16 连接约 4 MB/s），也可让 Agent 按 `MODELS.md` 用 ModelScope 链接下载 |
| 杀软报毒 | 网关是自签名 Go 程序，常见误报；加白名单即可 |

## 六、更新

0.0.2 起支持分层更新（程序层 / 资源层 / 模型层），0.0.4 继续支持：应用内检查 AtomGit 上的新版本，可下载并应用更新；`models/`、`data/`、`logs/` 保留，失败会回滚。详见源码仓库的 `docs/34`。

也可以下载新的完整 zip，解压覆盖程序文件；**保留** `models/`、`data/`、`logs/`。
