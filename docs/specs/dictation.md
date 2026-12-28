# 逐句听写

从[精听室和分层盲听](../使用说明.md#421-逐句听写)进入。选择已完成课程中的一句即可练习。听写面板与字幕编辑器各有自己的输入框，关闭面板后不会把听写写入校正或笔记。

## 数据与界面

- 面板独立选句，打开时暂停主播放器，保留主窗原句、位置、选段和未保存改动。临时切到纯听，关闭后还原。初次打开及换句后播放本句，可主动重听。
- 参考稿取当前课程台词键对应的已保存日文。每次切句、重听或揭晓均核对课程、当前行、台词标识、时间、偏移与保存稿。来源变化时面板失效。切回曾练过的句子，保留本次草稿，清除上一句的撤销栈，参考稿保持隐藏。
- 只从本地缓存 WAV 取本句偏移后的完整采样帧。收藏的前后留白保持原规则。未找到可用音频时提示并保留查看参考的能力，发现音源被替换时需重开。独立播放使用内存缓冲，关闭即停止。
- 听写输入、查看和播放使用原有[有效时长](today.md)统计。没有自动评分、复习排期、精听标记或远端请求。

## 核对方法

[听写实窗测试](../../tests/test_dictation421.py)使用合成节目核对日文预编辑和提交、播放快捷键隔离、重复回听、揭晓、菜单、两条全屏路径、错误音频、同序号换课及校正变化。[选段测试](../../tests/test_sentences.py)覆盖多句选段中独立播放一句、有效时长和关窗停止。真实输入法候选窗和实体声卡需另行验证。

## 开源参考

开发前核对了 [H5P Dictation 1.4.5 单句回放与输入](https://github.com/otacke/h5p-dictation/blob/5172aca8c078ed2a2844a7f0f95c418463946170/src/scripts/h5p-dictation-sentence.js#L90-L151)（MIT）、[Anki 24.11 对照输入和预期文本](https://github.com/ankitects/anki/blob/87ccd24efd0ea635558b1679614b6763e4f514eb/qt/aqt/reviewer.py#L749-L759)（AGPL-3.0-or-later）、[duolinting 的输入焦点处理](https://github.com/VeejaLiu/duolinting/blob/6ff9815b9de6633baff04e5c45c85ed5ddc478cf/web-app/src/lib/studyShortcuts.ts#L7-L43)（0.1.0，Apache-2.0）与 [Qt 6.12.1 输入法测试](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/tests/auto/widgets/widgets/qtextedit/tst_qtextedit.cpp#L2519-L2545)（商业许可或 GPL-3.0-only）。只参考交互和测试方法，复用本项目句界、音频截取与 Qt 播放器，未引入第三方代码或练习内容。
