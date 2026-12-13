# 安装 TelaCanvas 0.0.1（Windows x64）

> 推荐让 Agent 代做安装；手动步骤在最后。安装包：`TeleCanvas-0.0.1-win64.zip`（约 620MB，含 tela 运行时与 ffmpeg，**不含模型**）。

## 一、让 Agent 安装（推荐）

把下面这段发给你的 Agent，把 `<安装目录>` 换成你想要的位置（例如 `D:\Apps\TeleCanvas`）：

```text
请帮我安装 TelaCanvas 0.0.1：
1. 主仓 https://atomgit.com/Kevin911/tele-canvas ，到 Releases 的 v0.0.1 下载 TeleCanvas-0.0.1-win64.zip；
   国内 AtomGit 为主，GitHub 镜像 https://github.com/fufay/tele-canvas 备用。
2. 解压到 <安装目录>，解压后应得到 TeleCanvas 目录（含 TelaCanvas.exe、runtime、sidecar、licenses、models、启动TelaCanvas.cmd）。
3. 用包内 SHA256SUMS 校验（PowerShell: Get-FileHash 或 certutil -hashfile），确认 zip 的 sha256。
4. 检查 runtime/bin 中存在：tela.exe、tela.dll、h3.dll、cudart64_13.dll、cublasLt64_13.dll、ffmpeg.exe、ffprobe.exe。
5. 不要自动启动服务、不要设置开机自启；装完把安装路径、校验结果、缺失文件列表告诉我。
```

Agent 需要更多上下文时，让它读本文件与仓库 README。

## 二、手动安装

1. 下载 `TeleCanvas-0.0.1-win64.zip`（Releases → v0.0.1）；
2. 解压到任意目录，建议目录名 `TeleCanvas`，**路径不要含中文/空格**；
3. 双击 `启动TelaCanvas.cmd`：
   - 首次会提示输入访问口令（至少 6 位，记牢；局域网访问需要）；
   - 浏览器自动打开 <http://127.0.0.1:7416>；
4. 需要局域网其他设备访问时，用 `http://<本机IP>:7416`，并放行 Windows 防火墙的 7416 端口；
5. 停止服务：关掉启动窗口，或双击 `stop-gateway.bat`。

## 三、模型（安装包不含）

首次打开画布后，任何预设都会提示缺件。两种下载方式：

1. **应用内**：设置 → 模型下载，按提示勾选缺失文件下载（支持断点续传、进度恢复）；
2. **Agent 代下**：把解压目录里的 `MODELS.md` 交给 Agent，让它按清单下载到 `models/` 对应子目录；也可以自己从网盘/夸克拷贝。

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
  start-gateway.bat     启动（可改端口/口令）
  stop-gateway.bat      停止
  启动TelaCanvas.cmd    打开浏览器 + 启动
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
| 模型下载很慢 | 设置 → 模型下载里换源；或让 Agent 按 `MODELS.md` 用 ModelScope 链接下载 |
| 杀软报毒 | 网关是自签名 Go 程序，常见误报；加白名单即可 |

## 六、更新（0.0.1 手动）

0.0.1 为整包更新：下载新 zip，解压覆盖程序文件即可；**保留** `models/`、`data/`、`logs/`。

0.0.2 起支持分层更新（资源层小包 + 程序层整包），详见源码仓库的 `docs/34`。
