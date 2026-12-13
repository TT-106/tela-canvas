# 更新记录

## 0.0.1（2026-12-13）

首个 Windows x64 发行版。

- 画布：文生图 / 改图 / 文生视频 / 首尾帧 / 全能参考（Ref2VA）/ 视频编辑（Viggle Remake）
- 图片工具：AI 超分（RelayVSR ×2/×4、SeedVR2 3B/7B Sharp）、裁剪、切图、多角度、局部编辑、反推提示词
- 视频工具：视频超分、抽帧（首/当前/尾帧）
- 音频：Ref2VA 参考音频（wav/mp3/m4a/flac/ogg）；MiniMax Speech 2.8 音色库 + 台词配音（情绪/语速/力度/语气词/停顿）
- 模型：应用内下载（预设缺件 + 独立超分组件、断点续传）、自定义模型目录（外置 SSD）
- 设备监控小组件（显存/内存/温度 + 一键释放显存）
- 随包预设：官方 · FastH3 8 步（快）、官方 · 全能参考 INT8（Pika 优化）、官方 · H3-Image INT8 改图
- 安装包内含 tela 运行时与 ffmpeg；**不含模型权重**
- README 增加「本机 / 局域网」两种启动方式（回环 vs `--addr 0.0.0.0 --allow-remote`、防火墙、口令）
- 画布状态栏书本图标改为应用内「使用帮助」，内容与根目录 FEATURES.md 同步
- 夸克网盘模型包地址写入 README 与 MODELS.md

已知限制见 docs/FEATURES.md 第 9 节。
