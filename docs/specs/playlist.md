# 原声播放列表

[收藏页入口](../使用说明.md#424-原声播放列表) · [取音和排序](../../src/playlist424.py) · [队列与窗口](../../src/playlist_ui.py)

## 加入和回听

- 从全部收藏、收藏句子和难句本取当前卡或可见的筛选结果。按卡号去重。同一句里收藏不同词可分别回听。节目有多个版本时沿用节目库分组，标题相同的不同节目单独筛选。手动文本卡无存档时跳过。
- 按加入顺序播放，随机时保留当前卡为首项，每轮使用一份顺序。切换节目、关闭面板和停止会取消旧播放与句间等待。重开前复核卡片，移除列表项不写收藏或排期。回听时间按[实际播放](today.md)统计。
- 后台取音仅接收库路径、单条快照，使用独立只读连接，验证数据库身份、卡号和来源信息。切换条目时丢弃旧请求的结果。队列不写磁盘，切换账号或恢复备份时清空。

## 原片和存档

1. 卡片起止时间已含原来的偏移。可用本地 WAV 取完整采样点，常见压缩音视频用项目自带的 PyAV 解码首条音轨，按时间戳截取。只打开本机普通媒体文件，不读取联网地址或嵌套播放清单。
2. 原片不可用时尝试校验过的收藏 WAV。老存档有几种不同的前后留白，保留完整声音。两种来源都不可用时停在当前条目，提示跳过。单条限制 5 分钟、64 MiB，存档时长另容许 1 秒历史留白。
3. [播放测试](../../tests/test_playlist424.py)对照两期同文不同音的首尾采样、随机、倍速、延迟、缺音跳过、卡号复用和迟到回调。核验 16 条合成短音频以二倍速连续播放，末条停止。[AAC 测试](../../tests/test_playlist_source.py)对照压缩源中 550 毫秒的测试信号和下一段静音，检查头尾没有错位。

## 开发参考

在 GitHub 核对 [Qt Multimedia 6.12.1 播放器示例](https://github.com/qt/qtmultimedia/blob/1469cb18a238c2f3c442cc1a66e75a1dbf55e717/examples/multimedia/player/player.cpp#L430-L470)（示例可用 BSD-3-Clause）、[just_audio 0.10.6 的片段边界](https://github.com/ryanheise/just_audio/blob/454a24cac1c39442009f9e18ceccceac8e53d4a8/just_audio/lib/just_audio.dart#L3217-L3252)（MIT）、[AndroidX Media3 1.5.1 随机顺序](https://github.com/androidx/media/blob/76088cd6af7f263aba238b7a48d64bd4f060cb8b/libraries/exoplayer/src/main/java/androidx/media3/exoplayer/source/ShuffleOrder.java#L28-L104)（Apache-2.0）与 [asbplayer 1.25.0 的停顿取消测试](https://github.com/asbplayer/asbplayer/blob/d0966884f64b9d880c7c1441ed80bad30570395b/common/playback/controllers/auto-pause-controller.test.ts#L146-L158)（AGPL-3.0-or-later）。借鉴切源、队列与测试思路，复用已有播放器和标准库，不新增第三方组件。
