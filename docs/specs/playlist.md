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

## 后台与定时停止

4.2.5 起，主动选择[后台播放](../使用说明.md#425-后台播放与定时停止)可隐藏面板并保留播放器、暂停点和句间等待。底栏只显示序号、状态和剩余时间，避免原句出现在盲听页面。从底栏重开只管理队列，回到收藏页打开才使用当前筛选结果。关闭窗口、清空列表或手动停止时取消定时。

- [SleepTimer](../../src/playlist425.py) 根据单调时钟设置截止点，暂停不延长倒计时。节目筛选、追加和移除条目不改变截止点，清空除外。重新定时按新时长重新计算。在下一句、继续或接受解码结果前也检查截止点，避免计时通知晚到时误播。
- 返回其他页面保留实际播放计时。开启另一处回听时优先使用新音源。到期、报错或播放结束后退出后台，给出说明。账号切换时先让旧请求失效，清除队列和定时，再启用新窗口。
- [回归测试](../../tests/test_playlist425.py)覆盖暂停和续播、切页有效时长、键盘焦点、换节目、计时重设和取消、句间及加载时到期、切换同号卡片的两个库和迟到音频结果。只使用合成资料。

开发前参考 [Kasts 25.12.3 的定时器](https://github.com/KDE/kasts/blob/9d471235b57790924a4b1c5777d7dd23e421c2d1/src/audiomanager.cpp#L794-L834)（该文件 LGPL-3.0-or-later）、[VLC Android 3.6.5 的到期处理](https://github.com/videolan/vlc-android/blob/b75dbeda8d6468147332330bc648fbdf1ff0cb5b/application/vlc-android/src/org/videolan/vlc/PlaybackService.kt#L1975-L2005)（GPL-2.0-or-later）和 [AndroidX Media3 1.8.0 的后台控制测试](https://github.com/androidx/media/blob/b7bbc6e2bc3e45ff3ed99884c114c50f03bba5c9/libraries/session/src/test/java/androidx/media3/session/MediaSessionServiceTest.java#L709-L790)（Apache-2.0）。只取交互和验证思路，沿用现有 PySide6，不引入后台服务。

## 开发参考

在 GitHub 核对 [Qt Multimedia 6.12.1 播放器示例](https://github.com/qt/qtmultimedia/blob/1469cb18a238c2f3c442cc1a66e75a1dbf55e717/examples/multimedia/player/player.cpp#L430-L470)（示例可用 BSD-3-Clause）、[just_audio 0.10.6 的片段边界](https://github.com/ryanheise/just_audio/blob/454a24cac1c39442009f9e18ceccceac8e53d4a8/just_audio/lib/just_audio.dart#L3217-L3252)（MIT）、[AndroidX Media3 1.5.1 随机顺序](https://github.com/androidx/media/blob/76088cd6af7f263aba238b7a48d64bd4f060cb8b/libraries/exoplayer/src/main/java/androidx/media3/exoplayer/source/ShuffleOrder.java#L28-L104)（Apache-2.0）与 [asbplayer 1.25.0 的停顿取消测试](https://github.com/asbplayer/asbplayer/blob/d0966884f64b9d880c7c1441ed80bad30570395b/common/playback/controllers/auto-pause-controller.test.ts#L146-L158)（AGPL-3.0-or-later）。借鉴切源、队列与测试思路，复用已有播放器和标准库，不新增第三方组件。
