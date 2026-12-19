# TelaCanvas

面向 **MiniMax-H3 / Qwen-Image 2.1** 的本地无限画布：文生图、改图、文生视频、首尾帧、全能参考、视频编辑、视频续接、生成增强、生成时超分、超分、配音，全部在一块画布上连节点完成。

- Go 网关 + C++ sidecar + tela 本地推理引擎，Windows x64
- **不需要** Node、Python、CUDA Toolkit；需要 NVIDIA 显卡与驱动
- 模型不在安装包内，由应用内「模型下载」或 Agent 代下
- 当前版本 **0.0.4**

> **0.0.4 更新记录**：[完整更新记录](https://atomgit.com/Kevin911/tela-canvas/blob/main/docs/0.0.4-updates.md) · [简短更新摘要](https://atomgit.com/Kevin911/tela-canvas/blob/main/CHANGELOG.md) · [下载 v0.0.4](https://atomgit.com/Kevin911/tela-canvas/releases/v0.0.4)
>
> **长视频卡快速上手**：[docs/43-长视频卡快速上手.md](https://atomgit.com/Kevin911/tela-canvas/blob/main/docs/43-长视频卡快速上手.md)

## 仓库

| 用途 | 地址 |
|---|---|
| 主仓（国内推荐） | <https://atomgit.com/Kevin911/tela-canvas> |
| GitHub 镜像 | <https://github.com/fufay/tela-canvas> |
| 更新记录 | [CHANGELOG.md](https://atomgit.com/Kevin911/tela-canvas/blob/main/CHANGELOG.md) · [docs/0.0.4-updates.md](https://atomgit.com/Kevin911/tela-canvas/blob/main/docs/0.0.4-updates.md) |

发布包在 **Releases** 里，文件名形如 `TeleCanvas-0.0.4-win64.zip`。源码将在后续开放（包括 tela fork 的 Qwen / TAEH3 改动）；当前仓库先放发行包、安装说明与许可。

## 0.0.4 主要更新

- **长视频专用卡片**：新增长视频卡（最长 60s），按预设类型支持 T2V/T2VA、FL2VA、Ref2VA（含用户 clone）；默认「整段提示词」粘贴、自动按 ` || ` 拆窗，H3 用法统一为生成三段式；窗口参数在预设未提供时自动填 `124/22/warmup:4:5/local`，卡片直接显示窗口数；可一键复制用法给 agent。26s / 480p / INT4 / 3 张参考 / 6 窗已在 RTX 4060 Laptop 8GB 实测：总耗时 1045s，连续性非常好、几乎看不出接缝，切镜和运镜可用；480p 画质偏低。
- **Windows 管理面板**：新增 `TelaCanvasPanel.exe`（窗口 + 托盘），可启停/重启网关、查看日志、设置端口/口令/兜底底模；兜底底模可以留空，网关首单按任务预设懒加载模型，不再强制 `--tela-checkpoint`。
- **画布交互**：卡片拖动/缩放时显示对齐参考线（只显示，不吸附）；参考内容缩略图支持拖动排序，Prompt 参考标签顺序与任务参考顺序同步；拖动参考图不再把图片复制到画布。
- **运行时**：随包 tela fork 升级到 **0.5.23**（ABI v5，CUDA 12.8，`sm_75`/`sm_86`/`sm_89`/`sm_120`）；MP4 输出统一 BT.709 颜色标签；Qwen-Image 2.1 与 H3 回归通过，并合入 tela 0.5.23 上游修复。
- **启动与日志修复**：`--tela-checkpoint` 改为可选，无默认模型也能启动；网关日志文件打不开时回退到 stderr，避免自定义启动脚本重定向冲突。
- 长视频卡操作见 **[长视频卡快速上手](https://atomgit.com/Kevin911/tela-canvas/blob/main/docs/43-长视频卡快速上手.md)**。

## 0.0.3 主要更新

- **Qwen-Image 2.1 原生接入（tela fork）**：新增 `qwen-image` 家族与 4 个预设（文生图 8/9 步、图片编辑 8/9 步）；支持 INT8 Turbo、LoRA（`:fold`）、单图参考编辑、1K/2K；8GB 显卡可跑，4K 产品路径为 2K 生成 + RelayVSR 放大。
- **H3 视频 TAEH3 多帧采样预览**：升级 tela fork v0.5.22，生成中每步最多 8 帧轮播；缺 TAEH3 模型或旧 DLL 时自动回退单帧 PCA。
- **运行时**：随包 tela 为 fork v0.5.22（ABI v5，CUDA 12.8），同时含 Qwen-Image 2.1 与 TAEH3 预览支持；本包 CUDA 内核含 sm_75 / sm_86 / sm_89 / sm_120。
- **修复**：H3 首尾帧带参考图时 TAEH3 预览显存不足回退单帧、Ideogram 大图改图卡 16%、切换模型触发 sidecar 重启、0.0.2 同版本更新误报、Qwen LoRA `img_mlp.gate_up` 漏接、视频卡片完成态无缩略图、以及随 tela 0.5.22 合入的上游修复。

## 0.0.2 主要更新

- **视频续接**：视频节点工具/右键「续接」，填写续接秒数和提示词；自动取源视频尾部合法锚点，生成后把新段拼回原片，输出完整视频。
- **生成增强**：设置 → 偏好设置新增「加强画质（SLG）」「加强提示词跟随（Guidance）」两个全局开关，默认关闭；打开后运行安装目录里的 `restart-service.cmd` 手动重启网关和 sidecar 才生效（不会自动重启）。
- **生成时超分**：视频卡片设置新增「生成时超分」关闭 / 2×（3D）；按预设自动拆两段采样；长视频窗口、Viggle 重绘、带 DWD 适配器的预设自动禁用；需要先下载 Latent Upscaler 3D 模型。
- **Ideogram 4.6**：新增文生图 / 多图改图预设（模型需另下，许可为非商业）。
- **分层更新**：程序层 / 资源层分开更新，支持应用内检查、下载、应用更新与回滚。
- **运行时**：随包 tela 升级到 0.5.21，支持低内存启动参数 `--tela-ram-budget` / `--tela-spill-dir`。

## 安装（推荐：让 Agent 帮你装）

把下面这段直接丢给你的 Agent（DeepSeek Harness / Claude Code / Codex / WorkBuddy 等），把 `<安装目录>` 换成你想要的位置（例如 `D:\Apps\TeleCanvas`）：

```text
请帮我安装 TelaCanvas 0.0.4：
1. 主仓 https://atomgit.com/Kevin911/tela-canvas ，到 Releases 下载 TeleCanvas-0.0.4-win64.zip；
    AtomGit 下载不了时用 GitHub 镜像 https://github.com/fufay/tela-canvas 。
2. 解压到 <安装目录>（解压后目录名应为 TeleCanvas，里面有 TelaCanvas.exe、TelaCanvasPanel.exe、runtime、sidecar、web、assets、models、启动（本机）.cmd 和 restart-service.cmd）。
3. 检查 runtime/bin 里是否有 tela.exe、tela.dll、cudart64_12.dll、cublas64_12.dll、cublasLt64_12.dll、ffmpeg.exe、ffprobe.exe。
4. 不要自动启动服务；安装完成后告诉我：安装路径、包内 SHA256SUMS 是否校验通过、缺失了哪些文件。
```

手动安装：下载 zip → 解压到任意目录（目录名建议 `TeleCanvas`）→ 双击 `启动（本机）.cmd`（首次会要求设置访问口令）→ 浏览器打开 <http://127.0.0.1:7416>。

详细步骤、端口、口令、杀软误报等见 **[INSTALL.md](INSTALL.md)**（仓库里在 `docs/INSTALL.md`，安装包内也有）。

## 用法：本机 / 局域网

服务默认只允许监听回环地址；要给别人访问，必须显式加 `--allow-remote`，并且**必须**启用口令鉴权。

### 方式 A：仅本机（最安全，默认推荐）

双击 `启动（本机）.cmd`，等价于：

```bat
set TELA_CANVAS_PASSCODE=你的口令
TelaCanvas.exe --addr 127.0.0.1:7416 --auth passcode
```

浏览器打开 <http://127.0.0.1:7416>。只有本机能访问，不会被局域网扫到。

### 方式 B：局域网共享（家里/公司多台设备用）

双击 `启动（局域网）.cmd`，等价于：

```bat
set TELA_CANVAS_PASSCODE=你的口令
TelaCanvas.exe --addr 0.0.0.0:7416 --allow-remote --auth passcode
```

其他设备访问 `http://<本机IPv4>:7416`（`ipconfig` 查，例如 `192.168.1.23`）。

首次需要在**管理员** PowerShell 里放行防火墙：

```powershell
netsh advfirewall firewall add rule name="TelaCanvas 7416" dir=in action=allow protocol=TCP localport=7416
```

注意：

- 口令至少 6 位，`TELA_CANVAS_PASSCODE` 环境变量优先于命令行（口令不会出现在进程列表里）；
- 不要把 7416 端口映射到公网；要在公网用，请自己在前面加反向代理 + HTTPS；
- 不确定用哪种就选方式 A。

### 参数速查

| 参数 / 环境变量 | 作用 |
|---|---|
| `--addr 127.0.0.1:7416` | 监听地址；回环 = 仅本机 |
| `--addr 0.0.0.0:7416` + `--allow-remote` | 监听所有网卡（局域网） |
| `--auth passcode` / `TELA_CANVAS_AUTH` | 口令鉴权（局域网必须开） |
| `TELA_CANVAS_PASSCODE` / `--passcode` | 访问口令（建议用环境变量） |
| `--data-dir <目录>` | 数据目录（预设/设置/资产/音色库），默认程序目录下 `data/` |
| `--tela-models <目录>` | 模型目录，默认程序目录下 `models/`（也可在设置里改） |
| `--ffmpeg <路径>` | 指定 ffmpeg，默认自动找 `runtime/bin/ffmpeg.exe` |
| `--web-dir <目录>` | 用外部前端目录（默认内嵌 UI） |
| `--log-level debug` | 日志级别 |

改端口：把上面命令里的 `7416` 换成你要的端口，同时改防火墙规则和书签。

## 特色

- **tela 本地推理**：MiniMax-H3 与 Qwen-Image 2.1 跑在本机 NVIDIA 显卡（BSL 1.1 引擎随包），不依赖云端；
- **Sidecar 常驻 + 显存串行**：常驻 C++ sidecar 只加载一次模型，渲染/取消/释放显存由网关调度，超分与生成共用一把 GPU 闸门，8G 卡也不会被多任务抢爆；
- **采样预览**：H3 视频用 TAEH3 做多帧采样预览（0.5.22，每步最多 8 帧）；缺 TAEH3 模型时回退单帧 PCA；
- **预设系统**：底模 + 量化 + VAE + 采样参数 = 预设；内置 / 随包（官方 · 前缀）/ 我的三层，缺件可应用内下载，预设可复制、改参数、挂 LoRA；
- **一块画布**：图片/视频/音频/文本自由连线，参考即上游；裁剪、切图、超分、抽帧、配音都在节点工具里；
- **模型可搬**：模型目录可指向外置 SSD，程序和模型分离；下载器支持断点续传与进度恢复；
- **设备可见**：顶部小组件实时显示显存/内存/温度，一键释放显存。

详细功能（每个卡片怎么用、参数与限制）见根目录 **[FEATURES.md](FEATURES.md)**；应用内点书本图标也能看同一份说明。

## 功能

画布节点：图片 / 视频 / 音频 / 文本 / 组，任意拖线组合。核心能力：

- **文生图 / 改图**：H3-Image、Qwen-Image 2.1（INT8 Turbo，4 个内置预设，单图参考编辑）与 Ideogram 4.6；H3 参考图最多 9 张
- **文生视频 / 首尾帧 / 全能参考（Ref2VA）**：图片、视频、音频都可以当参考；支持 6 段参考音频
- **长视频专用卡**：最长 60s；默认整段提示词自动拆窗、H3 三段式用法、窗口时间轴/参考作用域/多帧预览；窗口参数和窗口数自动显示，支持参考图拖动排序；详见 [长视频卡快速上手](https://atomgit.com/Kevin911/tela-canvas/blob/main/docs/43-长视频卡快速上手.md)
- **视频编辑（Viggle Remake）**：文字换环境、换主体，未提到的元素自动保留
- **视频续接**：视频节点工具/右键「续接」，只填续接秒数和原文提示词；自动取尾部锚点、裁掉重复帧后拼回原片
- **生成增强**：设置 → 偏好设置里的「加强画质」「加强提示词跟随」全局开关（默认关，改完手动重启网关和 sidecar）
- **生成时超分**：视频卡片设置「生成时超分」关闭 / 2×（3D Latent Upscaler）；长视频窗口、Viggle 重绘、DWD 预设自动禁用
- **Ideogram 4.6**：文生图 / 多图改图（模型需另下，许可为非商业）
- **图片超分**：RelayVSR ×2/×4、SeedVR2 3B/7B Sharp，弹窗直接出结果
- **视频超分**：视频节点工具/右键菜单，保留原音轨
- **抽帧**：视频节点工具菜单取首帧/当前帧/尾帧
- **音色 + 配音**：「音色」页用文字描述生成音色（MiniMax Speech 2.8），画布音频卡片写台词合成，带情绪/语速/力度/语气词
- **设备监控**：顶部小组件显示显存/内存/温度，一键释放显存
- **Windows 管理面板**：独立 `TelaCanvasPanel.exe`，启停/重启网关、查看日志、设置端口/口令/兜底底模，窗口可收起托盘；不替代 `.bat`
- **模型管理**：应用内下载（预设缺件 + 独立超分组件）、自定义模型目录（可放外置 SSD）

每项功能的用法、参数与限制见 **[FEATURES.md](FEATURES.md)**（安装包里同样带一份）。

## 模型

安装包**不含模型权重**（几十 GB）。两种方式：

1. 应用内「设置 → 模型下载」：按预设缺件和独立组件逐个下载（支持断点、进度恢复）；
2. 把 `MODELS.md` 甩给 Agent，让它按清单代下，或自己从网盘/夸克拷贝（模型来源与分享方式由作者在发布平台说明，本仓库不提供模型分发）。

生成时超分需要先下载独立组件 **Latent Upscaler 3D**（`minimax_h3_latent_upscaler_3d_conv_v1_bf16.safetensors`，约 0.69GB，在「设置 → 模型下载」里）。Qwen-Image 2.1 预设需要 `qwen_image_2.1_turbo_int8_convrot.safetensors`（约 7.26GB）、`qwen3vl_8b_int8_convrot.safetensors`（约 9.35GB）和 `texture_fix_vae_for_qwen_image_2.1_bf16.safetensors`（约 0.68GB）；它们都已登记在模型下载页。H3 TAEH3 预览模型 `taeh3_decoder_int8.safetensors`（约 9.9MB，放 `vae_approx/`）是可选的。Ideogram 4.6 与 Qwen-Image 2.1 权重有各自的模型许可，下载与使用前请留意。

模型目录可改：设置 → 偏好设置 → 模型目录，保存后网关与 sidecar 自动重启。

## 许可与来源（重要）

本软件由多部分组成，许可各自独立：

| 组成 | 来源 | 许可 |
|---|---|---|
| TelaCanvas 自有代码（Go 网关、C++ sidecar、前端胶水） | 本项目 | **MIT**（见 `LICENSE`） |
| **tela 推理引擎**（`runtime/bin/tela.exe`、`tela.dll`，随包 fork 0.5.23；含 Qwen-Image 2.1 与 TAEH3 预览） | [Sfumato AI](https://sfumato.ai) 的 tela（含本项目的 fork 改动） | **BSL 1.1**（见 `licenses/tela-LICENSE.txt`） |
| **FFmpeg / ffprobe**（`runtime/bin`） | gyan.dev 2024-01-04 full_build | **GPL v3**（`licenses/ffmpeg-GPL.txt`；源码要约见 `licenses/ffmpeg-SOURCE-OFFER.txt`） |
| CUDA 运行库（`cudart64_12.dll`、`cublas64_12.dll`、`cublasLt64_12.dll`） | NVIDIA CUDA 发行包 | NVIDIA CUDA EULA（`licenses/NVIDIA-CUDA-EULA.txt`） |
| 无限画布前端 | fork 自 [basketikun/infinite-canvas](https://github.com/basketikun/infinite-canvas) | MIT（`licenses/infinite-canvas-LICENSE.txt`） |
| 随包预设（「官方 · 」前缀） | 本作者调优 | MIT |
| **模型权重**（MiniMax-H3、Qwen-Image 2.1、LoRA、Ideogram 等） | 各模型仓库 | 各模型自己的许可，**不在本包内** |

tela 使用门槛（BSL 1.1 Additional Use Grant 摘要）：

- 个人使用、非商业用途：免费；
- 高校/非营利机构的非商业研究与教学：免费；
- 个人、个体经营者或公司，总财力低于 100 万美元：免费；
- 超过上述范围，或要白标托管 / 对外提供 H3 推理 API：需向 Sfumato AI 购买商业许可；
- 2030-12-07 之后该版本自动转为 Apache-2.0。

FFmpeg 是 GPL 程序，源码与编译配置见 gyan.dev 的对应构建页；本包只分发未修改的官方二进制。

模型权重不在上述许可范围内，商用前请自行确认所用模型（MiniMax-H3、Qwen-Image 2.1、LoRA、Ideogram 4.6 等）的许可。其中 Qwen-Image 2.1 权重适用 Qwen Research License，商用需另行确认授权。

## 硬件与系统

- Windows 10/11 x64；NVIDIA 显卡（具体型号见下节「支持的显卡」），本包使用 CUDA 12.8 运行时（驱动 R570+）
- 显存：8GB 可跑 INT4/INT8 主流程与超分；12GB+ 更稳；7B Sharp 超分 8GB 也能跑
- 磁盘：程序 + 运行时约 1.6GB，模型按需 20–100GB
- 端口：7416（可在 `start-gateway.bat` 改）

## 支持的显卡

> 本表跟随 tela 版本更新，当前对应随包 tela fork 0.5.23。

`tela` 只支持 NVIDIA 显卡。本包 fork 内置 **Turing / Ampere / Ada / Blackwell** 的 CUDA 内核（`sm_75` / `sm_86` / `sm_89` / `sm_120`）。0.0.2 及之前官方预编译包只含 `sm_86` / `sm_89` / `sm_120`；`sm_75` 以前需自行编译，本包已加入。`sm_xx` 是 NVIDIA 的「计算能力」编号，同一架构的卡共用一套内核。按显卡系列对照：

| 显卡系列 | 架构 | 常见型号 | 支持 |
|---|---|---|---|
| RTX 30 系 | Ampere `sm_86` | RTX 3050 / 3060 / 3060 Ti / 3070 / 3070 Ti / 3080 / 3080 Ti / 3090 / 3090 Ti | ✅ 支持 |
| RTX 40 系 | Ada `sm_89` | RTX 4060 / 4060 Ti / 4070 / 4070 SUPER / 4070 Ti / 4070 Ti SUPER / 4080 / 4080 SUPER / 4090 / 4090 D | ✅ 支持 |
| RTX 50 系 | Blackwell `sm_120` | RTX 5060 / 5060 Ti / 5070 / 5070 Ti / 5080 / 5090 / 5090 D | ✅ 支持（可选用 NVFP4 权重） |
| 工作站 / 专业卡 | `sm_86` / `sm_89` / `sm_120` | A10、A40、RTX A4000 / A5000 / A6000、L4 / L40 / L40S、RTX 6000 Ada、RTX PRO 6000 Blackwell | ✅ 同架构可跑（未逐一验证） |
| DGX Spark | Blackwell `sm_121` | DGX Spark（GB10） | 🟡 需 ARM64 包 / 源码构建 |
| RTX 20 系、GTX 16 系 | Turing `sm_75` | RTX 2060 / 2060 SUPER / 2070 / 2070 SUPER / 2080 / 2080 SUPER / 2080 Ti、GTX 1650 / 1660 / 1660 SUPER / 1660 Ti、T4 | ✅ 本包已含 `sm_75` 内核 |
| GTX 10 系及更早 | Pascal / Maxwell `sm_60` / `sm_61` / `sm_50` | GTX 1050–1080 Ti、GTX 9 系 | ❌ 不支持 |
| 数据中心卡 | `sm_70` / `sm_80` / `sm_90` / `sm_100` | V100、A100、H100 / H200、B200 | ❌ 不支持 |

- 笔记本版 RTX 30 / 40 / 50 系与同名桌面卡架构相同，同样支持，只是显存更小。
- 显存门槛见上一节：8GB 起步（INT4/INT8 主流程），12GB+ 更从容。
- 不确定自己的卡：Windows 上执行 `nvidia-smi` 看型号，再对照上表。

## 低显存 / 低内存（tela 启动参数，给用户 Agent 的说明）

这些是 **tela 启动参数**，由网关在启动 tela/sidecar 时传入，**不是预设参数、也不是画布/任务参数**；改完要**重启 TelaCanvas** 才生效，不支持每个任务热切。

- `--tela-vram-budget` / 环境变量 `TELA_CANVAS_TELA_VRAM_BUDGET`：显存上限（**默认 `auto`**，让 tela 按本机可用显存自己规划；需要限制时再手动设，如 `6gb`/`8gb`）。
- `--tela-ram-budget` / 环境变量 `TELA_CANVAS_TELA_RAM_BUDGET`：主机内存上限（留空 = auto）。
- `--tela-spill-dir` / 环境变量 `TELA_CANVAS_TELA_SPILL_DIR`：内存/显存不够时 tela 流式溢写的目录（需可写、建议 NVMe、预留足够空间；留空 = tela 默认）。
- **`--tela-ram-budget` 与 `--tela-spill-dir` 是 tela 0.5.21 才有的参数**；如果你的 `runtime\bin\tela.exe --version` 低于 0.5.21，不要设这两项（只设 vram-budget）。

给用户 Agent 的配置提示（可直接复制）：

```text
请按本机配置决定 TelaCanvas 的低显存/低内存启动参数（改完需重启 TelaCanvas 才生效）：
1. 看显卡显存（nvidia-smi）和系统内存，再看磁盘空间；不要无脑把预算设到最小。
2. 在启动脚本（start-gateway.bat / 启动*.cmd / start-gateway.sh）里设置环境变量，或在启动命令后加参数：
   - TELA_CANVAS_TELA_VRAM_BUDGET=auto（默认，全部档位都适用；要保守可设 6gb/8gb 等）
   - TELA_CANVAS_TELA_RAM_BUDGET=8gb（仅 tela 0.5.21+；内存紧张时设，留空=auto）
   - TELA_CANVAS_TELA_SPILL_DIR=D:\tela-spill（仅 tela 0.5.21+；必须是可写 NVMe，容量要够）
3. 预算越低，tela 越频繁从内存/磁盘流式读权重，速度会越慢；显存/内存/磁盘不够会直接报错。
4. 不要把这些写进预设或任务参数；它们只在 TelaCanvas 启动时传给 tela。
```

`start-gateway.bat` / `start-gateway.sh` 里已留了注释示例（取消注释或直接改启动命令即可）。

## 更新策略

0.0.2 起支持分层更新（程序层 / 资源层 / 模型层），0.0.4 继续支持，见 `docs/34-发布与更新架构.md`（开发文档，随源码分发）：

- 启动后自动/手动检查更新（只查 AtomGit，状态栏版本号或「版本更新」入口）；有新版本时，版本弹窗可「下载并应用更新」；
- `web/`、`assets/` 资源层热替换；程序层 / 运行时写入 `.new`，重启时替换；`models/`、`data/`、`logs/` 不动；应用失败会自动回滚；
- Release 没有 `manifest.json` 时退回整包下载；也可以直接下载完整的 `TeleCanvas-<版本>-win64.zip` 覆盖程序文件（保留 `models/`、`data/`、`logs/`）。

## 开发

源码将在后续版本开放（包括 tela fork 的 Qwen / TAEH3 改动）。开发文档（架构、sidecar ABI、模型矩阵、发布流程）目前在私有工作区维护。

本仓库当前可以单独运行和自检的是随包「加速下载引擎」与浏览器接管脚本（纯标准库 / 无第三方依赖）：

```
engine/fast_engine.py       加速引擎（Python 3.9+，仅标准库），默认 127.0.0.1:7417
engine/verify_sources.py    探测 ModelScope 镜像并写回 assets/models-registry.json（需要外网）
web/fast-engine.js          浏览器端接管 /api/models/* 的脚本；引擎不可用时完全不介入
tests/fast-engine.test.mjs  接管脚本的 node:test 用例（最小 DOM/fetch 桩）
```

```bash
python3 engine/fast_engine.py --list                    # 列出缺失/已安装模型
python3 engine/fast_engine.py --serve                   # 启动 7417 引擎
python3 engine/verify_sources.py --dry-run              # 只校验 ModelScope 源，不写回
python3 -m unittest discover -s engine -p 'test_*.py'   # 引擎单元测试（离线，临时目录）
node --test tests/fast-engine.test.mjs                  # 接管脚本测试
```

引擎配置见 `engine/config.json`（`connections` / `hfConnections` / `segmentMb` / `reserveBytes` / `reuseRoots`，含义见 `INSTALL.md`）；模型目录优先级：`--models-root` > `data/settings/settings.json` > `TELA_CANVAS_TELA_MODELS` > 程序目录 `models/`。

---

## 交流群

有关使用和意见建议等请加群讨论，群内公告里有夸克盘链接，需要的模型都已经在云盘里，可以一次性下载到本地。

![TelaCanvas QQ 群二维码](qq-group-qrcode.png)
