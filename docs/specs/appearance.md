# 背景与个性化

[返回知识库](../README.md) · [操作说明](../使用说明.md#450-本地背景与预览)

## 本地背景与预览

4.5.0 将外观入口放在顶部。仅在用户选目录或加载已有设置时读取所选目录的第一层。不会枚举其他图片目录。后台按文件名排序，首次选择目录时跳过坏图。指定文件失效时暂用固定彩羽，保留原设置供重试。

- [读取和保存](../../src/appearance450.py)限制为本机普通图片，跳过链接和未下载的占位文件。核对目录与文件身份，先限制文件大小，再把校验过的字节交给对应格式的 Qt 解码器。缓存长边最多 2560 像素。应用前再次核对。
- [预览](../../src/appearance_ui.py)有独立的读取任务和横幅。应用时用 QSaveFile 写入当前学习库的 appearance450.json，成功后才更新主窗口。目录和文件名可能包含隐私，仅供本机使用。原图不复制，不随学习 ZIP、源码或应用包分发。
- [窗口控制器](../../src/appearance.py)只更新五处宽幅背景。节目封面、字幕、播放器和缩略图沿用原显示逻辑。切库或关窗废弃旧任务。

开发前核对 [Gwenview 25.04.3 的缩放和方向](https://github.com/KDE/gwenview/blob/5c5fb0973378eeeb3a7bb075b69523e7d4504a8f/lib/document/loadingdocumentimpl.cpp#L295-L323) 与 [Plasma 6.5.5 的预览](https://github.com/KDE/plasma-workspace/blob/cd778dd9ea49c2c3076204201e87eb881d4a7abd/wallpapers/image/imagepackage/contents/ui/config.qml#L63-L94)（均为 GPL-2.0-or-later）、[PowerToys 的路径检查](https://github.com/microsoft/PowerToys/blob/b38c64175f0ecc5efeabb1cc4baf5c2c9e4d0980/src/modules/MouseWithoutBorders/App/Class/LocalPathLease.cs#L267-L326)（MIT）和 [KConfigWidgets 6.15.0 应用前的测试](https://github.com/KDE/kconfigwidgets/blob/a3502de493098d692a8c87e5d1ec896c9842334f/autotests/kconfigdialog_unittest.cpp#L355-L379)（LGPL-2.0-or-later）。借鉴交互与测试边界，复用已有 Qt 依赖。

## 核对方法

[背景回归](../../tests/test_appearance450.py)用临时目录与合成图检查未选择时不扫描、坏图、预览后替换、取消、重启、切库和迟到任务。目录选择使用模拟返回值。Windows 窗口另用两张渐变图核对五个横幅、节目库缩略图、失效提示和恢复。升级与发布分别见[迁移测试](../../tests/test_migrate_install.py)和[隐私检查](../../tests/test_release_check.py)。
