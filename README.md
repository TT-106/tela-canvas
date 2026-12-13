# TelaCanvas

面向 **MiniMax-H3** 的本地无限画布：文生图、改图、文生视频、首尾帧、全能参考、视频编辑、超分、配音，全部在一块画布上连节点完成。

- Go 网关 + C++ sidecar + tela 本地推理引擎，Windows x64
- **不需要** Node、Python、CUDA Toolkit；需要 NVIDIA 显卡与驱动
- 模型不在安装包内，由应用内「模型下载」或 Agent 代下
- 当前版本 **0.0.1**

## 仓库

| 用途 | 地址 |
|---|---|
| 主仓（国内推荐） | <https://atomgit.com/Kevin911/tele-canvas> |
| GitHub 镜像 | <https://github.com/fufay/tele-canvas> |

发布包在 **Releases** 里，文件名形如 `TeleCanvas-0.0.1-win64.zip`。源码稍后分发，当前仓库只放发行包、安装说明与许可。

## 安装（推荐：让 Agent 帮你装）

把下面这段直接丢给你的 Agent（DeepSeek Harness / Claude Code / Codex / WorkBuddy 等），把 `<安装目录>` 换成你想要的位置（例如 `D:\Apps\TeleCanvas`）：

```text
请帮我安装 TelaCanvas 0.0.1：
1. 主仓 https://atomgit.com/Kevin911/tele-canvas ，到 Releases 下载 TeleCanvas-0.0.1-win64.zip；
   AtomGit 下载不了时用 GitHub 镜像 https://github.com/fufay/tele-canvas 。
2. 解压到 <安装目录>（解压后目录名应为 TeleCanvas，里面有 TelaCanvas.exe、runtime、sidecar、models）。
3. 检查 runtime/bin 里是否有 tela.exe、tela.dll、h3.dll、cudart64_13.dll、cublasLt64_13.dll、ffmpeg.exe、ffprobe.exe。
4. 不要自动启动服务；安装完成后告诉我：安装路径、包内 SHA256SUMS 是否校验通过、缺失了哪些文件。
```

手动安装：下载 zip → 解压到任意目录（目录名建议 `TeleCanvas`）→ 双击 `启动TelaCanvas.cmd`（首次会要求设置访问口令）→ 浏览器打开 <http://127.0.0.1:7416>。

详细步骤、端口、口令、杀软误报等见 **[docs/INSTALL.md](docs/INSTALL.md)**。

## 功能

画布节点：图片 / 视频 / 音频 / 文本 / 组，任意拖线组合。核心能力：

- **文生图 / 改图**：H3-Image 与作者调优的 INT8 改图预设；参考图最多 9 张
- **文生视频 / 首尾帧 / 全能参考（Ref2VA）**：图片、视频、音频都可以当参考；支持 6 段参考音频
- **视频编辑（Viggle Remake）**：文字换环境、换主体，未提到的元素自动保留
- **图片超分**：RelayVSR ×2/×4、SeedVR2 3B/7B Sharp，弹窗直接出结果
- **视频超分**：视频节点工具/右键菜单，保留原音轨
- **抽帧**：视频节点工具菜单取首帧/当前帧/尾帧
- **音色 + 配音**：「音色」页用文字描述生成音色（MiniMax Speech 2.8），画布音频卡片写台词合成，带情绪/语速/力度/语气词
- **设备监控**：顶部小组件显示显存/内存/温度，一键释放显存
- **模型管理**：应用内下载（预设缺件 + 独立超分组件）、自定义模型目录（可放外置 SSD）

每项功能的用法、参数与限制见 **[docs/FEATURES.md](docs/FEATURES.md)**。

## 模型

安装包**不含模型权重**（几十 GB）。两种方式：

1. 应用内「设置 → 模型下载」：按预设缺件和独立组件逐个下载（支持断点、进度恢复）；
2. 把 `MODELS.md` 甩给 Agent，让它按清单代下，或自己从夸克/网盘拷进 `models/`。

模型目录可改：设置 → 偏好设置 → 模型目录，保存后网关与 sidecar 自动重启。

## 许可与来源（重要）

本软件由多部分组成，许可各自独立：

| 组成 | 来源 | 许可 |
|---|---|---|
| TelaCanvas 自有代码（Go 网关、C++ sidecar、前端胶水） | 本项目 | **MIT**（见 `LICENSE`） |
| **tela 推理引擎**（`runtime/bin/tela.exe`、`tela.dll`、`h3.dll`） | [Sfumato AI](https://sfumato.ai) 的 tela | **BSL 1.1**（见 `licenses/tela-LICENSE.txt`） |
| **FFmpeg / ffprobe**（`runtime/bin`） | gyan.dev 2024-01-04 full_build | **GPL v3**（见 `licenses/ffmpeg-GPL.txt`、`ffmpeg-NOTICE.txt`） |
| CUDA 运行库（`cudart64_13.dll`、`cublasLt64_13.dll`） | NVIDIA CUDA 发行包 | NVIDIA CUDA EULA（随 tela 运行时分发） |
| 无限画布前端 | fork 自 [basketikun/infinite-canvas](https://github.com/basketikun/infinite-canvas) | MIT |
| 随包预设（「官方 · 」前缀） | 本作者调优 | MIT |
| **模型权重**（MiniMax-H3、LoRA、Ideogram 等） | 各模型仓库 | 各模型自己的许可，**不在本包内** |

tela 使用门槛（BSL 1.1 Additional Use Grant 摘要）：

- 个人使用、非商业用途：免费；
- 高校/非营利机构的非商业研究与教学：免费；
- 个人、个体经营者或公司，总财力低于 100 万美元：免费；
- 超过上述范围，或要白标托管 / 对外提供 H3 推理 API：需向 Sfumato AI 购买商业许可；
- 2030-12-07 之后该版本自动转为 Apache-2.0。

FFmpeg 是 GPL 程序，源码与编译配置见 gyan.dev 的对应构建页；本包只分发未修改的官方二进制。

模型权重不在上述许可范围内，商用前请自行确认所用模型（MiniMax-H3、LoRA、Ideogram 4.6 等）的许可。

## 硬件与系统

- Windows 10/11 x64；NVIDIA 显卡，驱动需支持 CUDA 13（cu134 运行时）
- 显存：8GB 可跑 INT4/INT8 主流程与超分；12GB+ 更稳；7B Sharp 超分 8GB 也能跑
- 磁盘：程序 + 运行时约 1.6GB，模型按需 20–100GB
- 端口：7416（可在 `start-gateway.bat` 改）

## 更新策略

0.0.1 为整包更新：换 exe / sidecar / runtime 后重启即可，`models/` 与 `data/` 不动。

0.0.2 起改为分层更新（程序层 / 资源层 / 模型层），改预设和兼容列表不必重发全量，见 `docs/34-发布与更新架构.md`（开发文档，随源码分发）。

## 开发

源码将在后续版本开放。开发文档（架构、sidecar ABI、模型矩阵、发布流程）目前在私有工作区维护。
