# 分层盲听

从精听室打开盲听。每次重新进入都从纯听开始，普通字幕模式和遮罩开关独立保留。参见[操作手册](../使用说明.md#420-分层盲听)。

| 层级 | 视频与学习字幕 | 操作 |
| --- | --- | --- |
| 纯听 | 遮挡完整视频，隐藏台词、节目名、侧栏、精读、讲解和词义弹窗 | 仍可播放、切句、重听和调整速度 |
| 日文 | 只显示转义后的当前日文，启用画面字幕带遮挡 | 不显示读音、提示色、译文或查词链接 |
| 假名重点 | 额外显示已有读音、收藏词底色和语法下划线 | 普通模式关闭生词色也可看提示，退出时不改该选项 |
| 译文讲解 | 显示已有中文和本句讲解，恢复普通查词和精读 | 不自动发起讲解。缺资料、正在处理或原文与改稿不一致时避免显示错句讲解 |

前三层按住「看答案」时只临时显示完整内容，保持按钮和面板位置稳定。松开、失焦、打开菜单、切句、换页或全屏切换时取消。按住时和前三层都禁止用 A、D、E 和 Shift 加上下方向键改动收藏、发起讲解或扩选。整段盲听的时间轴预览仅有时刻。

## 验收

- [test_blind420.py](../../tests/test_blind420.py) 以两句合成资料、一条中文和已有讲解核对层级、提示、快捷键、未保存校正、追问、焦点中断、普通全屏与最大化后的全屏。切换 F8 后保留原显示选项。
- [test_sentences.py](../../tests/test_sentences.py) 为横屏、竖屏和超宽画面分别注入单色测试帧，检查日文层可见，纯听时源画面色消失。另核对 R 的时间范围与按住查看时的操作限制。真实视频的硬字幕可能出现在遮罩带之外，完整遮挡只适用于纯听。

## 参考与取舍

开发前核对了 asbplayer 的[字幕可见性](https://github.com/asbplayer/asbplayer/blob/b0676fb8b8dabc08b470876808c4f87f932f4959/common/playback/controllers/subtitle-visibility-controller.ts#L42-L125)和[全屏测试](https://github.com/asbplayer/asbplayer/blob/b0676fb8b8dabc08b470876808c4f87f932f4959/extension/src/controllers/subtitle-controller.test.ts#L440-L484)（AGPL-3.0-or-later）、Memento 的[临时字幕显示](https://github.com/ripose-jp/Memento/blob/27b786b7cfca54220ae38e1919cd1b7f850106ab/src/qml/controls/Player.qml#L284-L336)（GPL-2.0-only）及 Qt 的[按钮事件](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/widgets/widgets/qabstractbutton.cpp#L1128-L1147)（商业许可或 LGPL-3.0-only、GPL-2.0-only、GPL-3.0-only）。沿用项目的 PySide6 控件、播放器、例句高亮和本地校正数据，未移植外部源码或引入新依赖。
