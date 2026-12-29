# 背景与个性化

[返回知识库](../README.md) · [操作说明](../使用说明.md#4571-我的页内折叠)

## 我的页内折叠

4.6.0 起，[备份与恢复](stability46.md#分库滚动备份)也成为独立折叠栏。以下为 4.5.7.1 的布局记录。

2026-12-29 在 4.5.7.1 按个人中心示意图调整入口。顶部「我的」直达个人中心，沿用主导航的任务拦截、播放与换库规则。页面保留头像、学习成就、账号与服务、学习设置和本机学习备份。原「我的下载」改名为「我的资源」，与「外观」一起放在备份下面。

- [AccountPage 和 SectionButton](../../src/account_ui.py) 在同一滚动页提供两条独立标题，默认收起。点整行、按空格、回车或数字键盘回车切换，箭头和选中状态同步。不创建第二个窗口。展开后使标题和首批操作可见，Tab 可直接进入本栏。离开「我的」时收起两栏并回到顶部。
- [外观内容](../../src/appearance_ui.py) 和个人中心共用垂直滚动。展开资源保留外观草稿。点「应用」保存背景和轮播，取消、按外观内容中的 Esc、收起本栏或离开时丢弃未应用的草稿。已保存的主题不受影响。[原轮播](../../src/appearance.py)在编辑期间暂停，取消后续计，应用后按新设置计时。
- [资源面板](../../src/downloads455.py) 首次展开时创建，再次展开刷新同一实例。收起时停止预览，迟到的扫描结果不能启动隐藏面板的解码。下载文件、内嵌封面和[原有预览边界](#我的菜单与下载预览)保持不变。空目录隐藏网格，仍可打开文件夹或找回旧下载。有文件时[网格](../../src/download_icons456.py)按列数显示一到两排，滚轮到达边界后继续滚动外层。

### 4.5.7.1 开源复用

- 核对 Qt 6.12.1 的 [QToolBox](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/widgets/widgets/qtoolbox.cpp#L388-L403)、[QScrollArea](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/widgets/widgets/qscrollarea.cpp#L432-L462) 和[滚轮边界](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/widgets/widgets/qabstractslider.cpp#L693-L717)（商业许可或 LGPL-3.0-only、GPL-2.0-only、GPL-3.0-only）。QToolBox 选择新项时隐藏旧项，本版需要同时展开两个区域，采用项目已有 PySide6 可勾选按钮、布局和滚动容器。
- 比对 [Qt 内容显隐示例](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/tests/manual/examples/widgets/dialogs/extension/finddialog.cpp#L22-L75)与[图标视图示例](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/examples/widgets/gallery/widgetgallery.cpp#L349-L366)（商业许可或 BSD-3-Clause）及 KDE KWidgetsAddons 6.18.0 [折叠尺寸](https://github.com/KDE/kwidgetsaddons/blob/a755cffa7f629abee2d9ba9cd19ac0c035a6e69f/src/kcollapsiblegroupbox.cpp#L99-L130)和[键鼠处理](https://github.com/KDE/kwidgetsaddons/blob/a755cffa7f629abee2d9ba9cd19ac0c035a6e69f/src/kcollapsiblegroupbox.cpp#L238-L279)（LGPL-2.0-or-later）。借鉴显隐和尺寸变化时的交互，用现有 QTest 验证，无新增依赖或上游代码移植。

### 4.5.7.1 验收

分工包括外观生命周期、资源视图和独立测试。主代理集成入口，核对差异并用 Windows 合成学习库检查以下场景。

1. [导航与键盘](../../tests/test_account455.py)　从精听室直接进入个人中心。点击标题左右两侧、反序展开和重复开合。修正后，按 Tab 进入当前主题或资源刷新按钮，Shift+Tab 返回标题。
2. [外观](../../tests/test_appearance450.py)与[轮播](../../tests/test_appearance451.py)　在 1120 × 670 窗口检查「应用」完整可见，无额外横向滚动。打开资源后仍可继续选择背景，取消后计时恢复，迟到的图片不覆盖新草稿。
3. [资源](../../tests/test_downloads455.py)与[学习库切换](../../tests/test_profiles365.py)　空目录、长文件名、缩略图、滚轮边界和隐藏后扫描完成均可复测。窗口从六列变七列时即使单格同宽也要重新计算高度。切换账号后不显示前一个库的预览或草稿。

## 我的菜单与下载预览

2026-12-29 在 4.5.7 根据使用反馈收起原先占一行的三个栏目，减少冗余布局开关，让下载的节目可以看图辨认。此处记录当时的菜单设计。4.5.7.1 改为[我的页内折叠](#我的页内折叠)。

- **导航**　[AccountMenu](../../src/account_ui.py) 锚定顶部「我的」。再点、点外部或按 Esc 关闭，鼠标或键盘确认「个人中心」「外观」「我的下载」才切页。在播放或编辑背景时只展开和收起菜单，播放状态和草稿应保持不变。切换栏目后重新展开，当前项有选中提示。
- **布局**　[外观页](../../src/appearance_ui.py) 保留三档主题和背景、轮播。选主题立即保存，恢复固定彩羽后点「应用」才保存背景。旧设置中的 `compact` 和 `simple` 仅为回退保留，不因启动重写文件。即使两项原先都开，[工作区](../../src/workspace35.py)也用默认间距，[播放条](../../src/studio_layout.py)保留单句循环、逐句停和 A–B。已存的字体、字号和遮罩等参数继续生效。
- **预览**　[下载网格](../../src/download_icons456.py) 按比例展示画面。[调度器](../../src/download_previews457.py) 在滚动或调整尺寸后优先加载可见项，至多两个后台任务。每个窗口仅在内存缓存，平时最多 128 项，大视口按可见数量临时增至最多 512 项。刷新重试失败文件，切页、关闭或切换学习库时丢弃过期结果。加载中、无图或超限仍有原图标。
- **文件边界**　核对下载目录、文件身份和读前读后的状态。[解码器](../../src/media_preview457.py) 只向已有 PyAV 提供本地文件流，限制格式并拒绝另开资源。单次读取预算 16 MiB，检查取消和两秒协作截止时间。视频优先取接近前三分之一且不晚于 45 秒的关键帧起点，短片从头开始，最多试 24 帧避开黑场。音频只读文件内标记为附图的 JPEG、PNG、BMP 或 WebP，优先正面封图。没有读取旁边图片或联网补图的功能。

### 4.5.7 复用依据

- 对照 [Qt 6 的菜单事件](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/widgets/widgets/qmenu.cpp#L2307-L2316)和[键盘操作](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/widgets/widgets/qmenu.cpp#L2919-L2943)（商业许可或 LGPL-3.0-only、GPL-2.0-only、GPL-3.0-only），沿用 PySide6 的 QMenu。参考 [Arke 设置兼容处理](https://github.com/Koimsurai/Arke/blob/00edfa5389300ec144a1b2aa86dfda242087c554/crates/app/src/settings.rs#L1388-L1399)（AGPL-3.0-only，另有 NOTICE），本项目继续保留旧字段，取消对应界面和运行时分支。
- 对照 [Dolphin 25.08.0 可见项调度](https://github.com/KDE/dolphin/blob/dc91aba463788ee2df4dfd9aaed8425ca0ab7215/src/kitemviews/kfileitemmodelrolesupdater.cpp#L900-L939)（GPL-2.0-or-later）和 [Qt 异步缩图示例](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/examples/qtconcurrent/imagescaling/imagescaling.cpp#L68-L90)（商业许可或 BSD-3-Clause），按现有学习库生命周期取消任务，无需引入文件管理器组件。
- 复用 [PyAV 19.1.0 文件接口](https://github.com/PyAV-Org/PyAV/blob/91ae9870e771b8c37e5bd101d3b6852cf4dc8283/av/container/core.nim#L458-L505)与[附图标记](https://github.com/PyAV-Org/PyAV/blob/91ae9870e771b8c37e5bd101d3b6852cf4dc8283/av/stream.nim#L14-L26)（BSD-3-Clause）。核对 FFmpeg 9.0 的 [ID3](https://github.com/FFmpeg/FFmpeg/blob/d32b387f2b0a484599d4587d651891f0c63c4238/libavformat/id3v2.c#L1207)、[FLAC](https://github.com/FFmpeg/FFmpeg/blob/d32b387f2b0a484599d4587d651891f0c63c4238/libavformat/flac_picture.c#L172) 和 [MOV](https://github.com/FFmpeg/FFmpeg/blob/d32b387f2b0a484599d4587d651891f0c63c4238/libavformat/mov.c#L252) 封面处理（所查源文件 LGPL-2.1-or-later）。未移植上游代码或新增依赖，打包库的许可仍按[分发清单](../distribution.md)核对。

### 4.5.7 验收

分工覆盖媒体解码、网格绘制与任务调度、布局兼容三部分。主代理负责菜单、集成审查、独立实测和桌面交接。

用 [菜单测试](../../tests/test_account455.py)、[旧设置与全屏测试](../../tests/test_appearance453.py)、[下载页测试](../../tests/test_downloads455.py)和[媒体样本测试](../../tests/test_media_preview457.py)复核上述行为。Windows 临时库中实测鼠标、键盘、主题切换、带封面和无封面音频、黑片头、损坏文件、滚动和刷新。308 项合成目录中 203 个可见项均按预期显示，缩窗后缓存回到 128 项。复测仅有容器时长的视频可跳过黑片头，大窗口可见项超过 128 个时仍能加载。更新播放列表交接测试，在确认菜单不切页后选择个人中心，验证换库停止旧音频。未穷举编解码组合，未实测实体跨屏或调用外部播放器。

## 系统主题与下载图标

2026-12-29 在 4.5.6 调整主题操作和下载浏览方式。此处记录当时行为，当前操作见[使用说明](../使用说明.md#457-我的菜单与下载预览)。

- [主题卡](../../src/theme_tiles456.py)依次显示浅色、深色及左右分色的跟随系统。三张卡共用一个 Tab 停靠点，方向键循环切换，Home 和 End 跳首尾。选中的边框表示偏好，旁边的文字说明实际配色。系统变化只刷新跟随系统的窗口，未知时沿用浅色回退。
- [主题保存](../../src/appearance.py)只替换当前库已提交设置中的 `theme`，沿用原配置和原子写入。重复选中不写盘，写入失败恢复原选择。主题与背景读取、轮播计时、布局草稿分开，迟到的预览采用最新主题。取消或「重置背景与布局」都保留已存主题。
- [下载网格](../../src/download_icons456.py)按控件宽度排布，按类型共用播放和波形图标，保留完整名称提示、类型、大小及修改时间。无需解码媒体或另存缩略图。[下载页](../../src/downloads455.py)沿用分库和打开前校验。选中后按 Enter 或双击只打开一次，点击空白后回车不应打开上一项。

### 4.5.6 调研与验证

- 界面与主题分工核对 Arke 的[预览卡与键盘](https://github.com/Koimsurai/Arke/blob/00edfa5389300ec144a1b2aa86dfda242087c554/crates/app/src/workspace/settings_panel/tiles.rs#L140-L351)、[即选即存](https://github.com/Koimsurai/Arke/blob/00edfa5389300ec144a1b2aa86dfda242087c554/crates/app/src/workspace/settings_panel.rs#L5-L13)与[系统配色判断](https://github.com/Koimsurai/Arke/blob/00edfa5389300ec144a1b2aa86dfda242087c554/crates/app/src/workspace/look.rs#L35-L61)。其[许可](https://github.com/Koimsurai/Arke/blob/00edfa5389300ec144a1b2aa86dfda242087c554/Cargo.toml#L25-L30)为 AGPL-3.0-only，另有 [NOTICE](https://github.com/Koimsurai/Arke/blob/00edfa5389300ec144a1b2aa86dfda242087c554/NOTICE) 条款。仅借鉴该交互。按本项目的学习库和现有保存方式实现，独立绘制精听室示意图，未引入 Arke 源码、图标、其他偏好或依赖。
- 兼容性与下载分工核对 Qt 6.12.1 的 [Windows 配色处理](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/plugins/platforms/windows/qwindowstheme.cpp#L510-L524)、[图标视图](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/widgets/itemviews/qlistview.cpp#L98-L124)和[网格测试](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/tests/auto/widgets/itemviews/qlistview/tst_qlistview.cpp#L375-L436)。复用现有 PySide6 的 QStyleHints 通知和 QListWidget 图标模式，沿用 Qt 商业或 LGPL-3.0 / GPL-2.0 / GPL-3.0 许可选项及[分发审查](../distribution.md)。测试仅参考场景，未复制商业或 GPL-3.0-only 测试代码。
- 主代理用合成库核对两种配色、缩放、键盘操作、图片加载期间切主题和重启。修正图标宽度恰好填满时少排一列、空白处回车误开旧项的问题。[下载回归](../../tests/test_downloads455.py)覆盖窄窗、长名称及打开次数，[主题回归](../../tests/test_appearance454.py)覆盖 Qt 测试进程配色通知、写入失败和分库隔离，[交互回归](../../tests/test_account455.py)覆盖离页及迟到的图片。未修改 Windows 系统设置，未实测外部播放器或实体跨屏。

## 我的外观与下载

2026-12-29 在 4.5.5 按使用反馈减少设置项，集中管理下载。下面 4.5.0 到 4.5.4 各节保留设计沿革。旧顶部入口、独立外观对话框、六套预设和阅读调节项在本节记录。主题和下载浏览方式以 4.5.6 为准。

- [个人中心](../../src/account_ui.py)用互斥按钮切换个人中心、外观和我的下载。[外观页](../../src/appearance_ui.py)在主窗内编辑草稿。打开时暂停轮播，应用成功才保存。取消、Esc、换页或关闭都丢弃草稿和过期加载结果。保存失败时保留可重试的选择。
- [配色](../../src/themes454.py)限定为 `light`、`dark`、`system`。无配置或读取到旧版六个主题标识时跟随系统，无法判断系统颜色时使用浅色。跟随模式监听 Qt 通知，只改变当前库窗口，不写系统设置。验证切换后精听词块、搜索与复习文字、热力图都能读清，隐藏的答案保持隐藏。
- [配置](../../src/appearance450.py)保留原格式和已保存的字体、字号、亮度、遮罩与模糊，无旧值则沿用原默认效果。更换背景和「恢复默认外观」也要保留这五项。继续提供选图、轮播、紧凑布局和简洁播放。
- [我的下载](../../src/downloads455.py)按 `Window.study_home` 隔离访客与账号。沿用 `下载视频` 以兼容课程、收藏和升级路径。单次下载可改文件名，批量任务使用同一目录。列表后台读取目录第一层，排除空文件、链接、暂存片段和子目录。按时间倒序，打开时复核文件身份，工作线程在窗口关闭后丢弃结果。
- [独立音轨](../../src/download_audio455.py)在在线提取完成后另存课程 WAV，原缓存继续用于精听。打开列表时检查当前库有 `audio=true` 且无本地 `source` 的课程，用文件大小和内容比对去重。课程名变化不会重复复制。只删除下载副本时可再次补齐。识别依据来自旧元数据，缺失或有本地来源的课程不自动补录。
- 旧偏好只记录一个目录，无法确认该处每个文件是否由本应用下载。仅在「找回旧下载」提供起始位置，由学习者多选，复制到临时文件，完成后再命名，冲突时加编号。原文件和课程路径不动。下载媒体与位置只留本机，不放入学习 ZIP。

### 4.5.5 调研与验证

- 主代理负责整合、复查、回归和交接。直接使用现有 PySide6 对应的 Qt 6.12.1 [QStackedWidget](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/widgets/widgets/qstackedwidget.cpp#L20-L43)、[QButtonGroup](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/widgets/widgets/qbuttongroup.cpp#L29-L54) 和 [QStyleHints](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/gui/kernel/qstylehints.cpp#L133-L156)。沿用 Qt 商业或 LGPL-3.0 / GPL-2.0 / GPL-3.0 许可选项和[分发审查](../distribution.md)。
- 界面分工参考 Windows Terminal 1.23.12811.0（MIT）的[设置草稿](https://github.com/microsoft/terminal/blob/96f13a15deed0f2a0e4fc5e8a66847b51c0e78db/src/cascadia/TerminalSettingsEditor/MainPage.cpp#L504-L512)与[预览](https://github.com/microsoft/terminal/blob/96f13a15deed0f2a0e4fc5e8a66847b51c0e78db/src/cascadia/TerminalSettingsEditor/GlobalAppearanceViewModel.cpp#L18-L25)。本项目复用已有轮播控制器，避免引入另一套设置存储。
- 配色与兼容性分工参考 [Anki 25.02.7](https://github.com/ankitects/anki/blob/98253c81cb3c4d203acec48d6eae6b488bf484d0/qt/aqt/theme.py#L210-L244)（AGPL-3.0-or-later）的三档切换和 [KColorScheme 6.18.0](https://github.com/KDE/kcolorscheme/blob/ba3ccfcd1b049e7b6a078765e5ef76803dde2afb/src/kcolorschememanager.cpp#L155-L166)（LGPL-2.0-or-later）的系统通知逻辑，按库限制刷新范围。
- 下载分工参考 Chromium 133.0.6943.53（BSD-3-Clause）的[历史记录](https://github.com/chromium/chromium/blob/9a80935019b0925b01cc21d254da203bc3986f04/components/history/core/browser/download_database.cc#L322-L326)与[主动打开](https://github.com/chromium/chromium/blob/9a80935019b0925b01cc21d254da203bc3986f04/chrome/browser/ui/webui/downloads/downloads_dom_handler.cc#L268-L280)，以及 qBittorrent 5.0.4 的[打开本机文件和父目录](https://github.com/qbittorrent/qBittorrent/blob/100ee5dbe0eacfff30147ad1ee666d5c5eb35eb5/src/gui/utils.cpp#L126-L159)（[源码 GPL-2.0+、包 GPL-3.0+](https://github.com/qbittorrent/qBittorrent/blob/100ee5dbe0eacfff30147ad1ee666d5c5eb35eb5/COPYING)）。本库直接列出现存文件，无需新建历史数据库。以上外部应用仅参考交互，未复制源码或新增依赖。
- [整合测试](../../tests/test_account455.py)覆盖换页、旧音轨、重复刷新及隐藏答案。[下载测试](../../tests/test_downloads455.py)覆盖同名、失败、打开、队列和跨库隔离。[主题测试](../../tests/test_appearance454.py)用模拟系统通知核对响应。曾在深色下复现统计空白日底色过暗，保留热力图原来的文字和底色搭配后复查通过。

## 本地背景与预览

4.5.0 将外观入口放在顶部。仅在用户选目录或加载已有设置时读取所选目录的第一层。不会枚举其他图片目录。后台按文件名排序，首次选择目录时跳过坏图。指定文件失效时暂用固定彩羽，保留原设置供重试。

- [读取和保存](../../src/appearance450.py)限制为本机普通图片，跳过链接和未下载的占位文件。核对目录与文件身份，先限制文件大小，再把校验过的字节交给对应格式的 Qt 解码器。缓存长边最多 2560 像素。应用前再次核对。
- [预览](../../src/appearance_ui.py)有独立的读取任务和横幅。应用时用 QSaveFile 写入当前学习库的 appearance450.json，成功后才更新主窗口。目录和文件名可能包含隐私，仅供本机使用。原图不复制，不随学习 ZIP、源码或应用包分发。
- [窗口控制器](../../src/appearance.py)只更新五处宽幅背景。节目封面、字幕、播放器和缩略图沿用原显示逻辑。切库或关窗废弃旧任务。

开发前核对 [Gwenview 25.04.3 的缩放和方向](https://github.com/KDE/gwenview/blob/5c5fb0973378eeeb3a7bb075b69523e7d4504a8f/lib/document/loadingdocumentimpl.cpp#L295-L323) 与 [Plasma 6.5.5 的预览](https://github.com/KDE/plasma-workspace/blob/cd778dd9ea49c2c3076204201e87eb881d4a7abd/wallpapers/image/imagepackage/contents/ui/config.qml#L63-L94)（均为 GPL-2.0-or-later）、[PowerToys 的路径检查](https://github.com/microsoft/PowerToys/blob/b38c64175f0ecc5efeabb1cc4baf5c2c9e4d0980/src/modules/MouseWithoutBorders/App/Class/LocalPathLease.cs#L267-L326)（MIT）和 [KConfigWidgets 6.15.0 应用前的测试](https://github.com/KDE/kconfigwidgets/blob/a3502de493098d692a8c87e5d1ec896c9842334f/autotests/kconfigdialog_unittest.cpp#L355-L379)（LGPL-2.0-or-later）。借鉴交互与测试边界，复用已有 Qt 依赖。

## 轮播方式

4.5.1 的[轮播设置](../使用说明.md#451-轮播方式)随当前学习库保存。原来的单图设置默认顺序，启动与定时都关闭。

- 顺序按文件名忽略大小写排列，同名再按原名排序。从当前位置往后找，到末尾回到开头。随机时打乱其他候选。两种方式均跳过损坏的文件，逐一尝试，最后才试当前图。没有可用图时暂用固定彩羽，停止计时，保留配置。
- 启动换图只在加载已选目录时前进一次。定时间隔可选 1、5、10、15、30 或 60 分钟。由主窗口的单次 QTimer 发起后台读取，成功后重新计时。仅当选择改变才自动写回。启动换图保存失败时重新读取上次选图。定时保存失败时若原图仍可用则保持原图，下一次再试。
- 点「外观」暂停倒计时并取消在途读取。预览、停止和选项都等点「应用」才生效。取消恢复剩余时间。切库和关窗丢弃旧任务。换图只重绘宽幅背景，音视频、字幕选择和未提交输入沿用原状态。

[回归](../../tests/test_appearance451.py)覆盖顺序、随机、单图、失效项、暂停、停止和迟到任务。用合成节目缩短定时器，核对播放源、进度、编辑框文字和光标。完整分钟间隔按定时器设置核对。

参考 [Plasma 6.5.5 的单次计时](https://github.com/KDE/plasma-workspace/blob/cd778dd9ea49c2c3076204201e87eb881d4a7abd/wallpapers/image/plugin/imagebackend.cpp#L38-L50)、[Gwenview 25.04.3 的播放顺序](https://github.com/KDE/gwenview/blob/5c5fb0973378eeeb3a7bb075b69523e7d4504a8f/lib/slideshow.cpp#L68-L130)、[Kodi 21.2 的坏图跳过](https://github.com/xbmc/xbmc/blob/d1a1d48c3cb3722d39264ffdd8132f755ffecd27/xbmc/pictures/GUIWindowSlideShow.cpp#L434-L487)（均为 GPL-2.0-or-later）和 [AndroidX Media 1.6.1 的随机边界测试](https://github.com/androidx/media/blob/839c4a90f2ab36e48be73e1b5e907f3283dce72e/libraries/exoplayer/src/test/java/androidx/media3/exoplayer/source/ShuffleOrderTest.java#L32-L125)（Apache-2.0）。沿用 Qt 定时器与原有图片读取流程，未复制外部代码。

## 背景可读性

4.5.2 在[可读性页](../使用说明.md#452-背景可读性)调整亮度（−50 至 50）、额外遮罩（0 至 80）和模糊（0 至 20）。三项初值均为零，旧配置沿用默认值。只改滑块不重新读取目录。切图保留三项，恢复这三项不影响轮播和图片位置。

宽幅横幅先处理图像，再显示文字。自选图片的文字区有独立暗底，即使额外遮罩为零也保持保护。模糊通过平滑缩小与放大模拟，处理范围限于横幅背景，视频、字幕、节目封面和缩略图单独显示。不会写回原图。

[回归用例](../../tests/test_appearance452.py)用合成图检查明暗、模糊、实时预览、取消、应用和重启。另在 Windows 检查节目库、精听室与收藏回听。调到最高亮度时，纯白图左侧采样底色为 RGB(78, 79, 100)，小标签与底色对比度约 4.90∶1，原来约 2.70∶1。实测仅代表该图的采样区域，不能据此推断所有照片的可读性。

开发前参考 [Plasma 6.4.5 的背景分层](https://github.com/KDE/plasma-workspace/blob/d9a08be85dd0ca597f70aa1dd15334e2c9136aca/lookandfeel/components/WallpaperFader.qml#L1-L54)、[Gwenview 25.12.3 的亮度与恢复](https://github.com/KDE/gwenview/blob/8ba679805fc516ccfb3363db83e973092e632fdd/lib/bcg/bcgwidget.cpp#L49-L102)（均为 GPL-2.0-or-later）、[Qt 6.12.1 的缩放模糊](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/gui/painting/qimageeffects.cpp#L293-L317)（可选 LGPL-3.0-only）和 [axe-core 4.10.3 的图片背景测试](https://github.com/dequelabs/axe-core/blob/f49c1c49b5eafe1f8065e07c314f75968dd91333/test/checks/color/color-contrast.js#L219-L249)（MPL-2.0）。只采用交互和验证思路，使用 Qt 公开接口。

## 字体与布局

4.5.3 的[字体与布局](../使用说明.md#453-字体与布局)和背景共用学习库内的外观设置。原有配置默认使用原字体、原字号、常规布局和完整播放条。字体预设保存稳定标识，字号为逻辑像素增量，缺少对应字形时由系统回退。没有附带字体文件。

- 阅读字体影响精听室的日中字幕、原文、译文、跟读和分词。假名跟随字号调整，重新计算分词区域和点击范围。[CaptionArea](../../src/reading453.py) 按播放区域宽度计算换行高度，过长时允许滚动。换句回顶，盲听仍按当前层级限制可见文字。预览使用示例，确认后才更新主窗。轮播只换图片时不刷新字体。
- 紧凑模式压缩导航和页面留白。简洁模式将原有单句循环、逐句停和 A–B 放入更多菜单。关闭简洁模式时按原顺序移回，保留原控件和信号连接。沿用常规和最大化两种全屏路径，保持原有输入焦点和快捷键规则。
- [回归](../../tests/test_appearance453.py)核对配置、预览、取消、应用、恢复、按键和学习位置。另在 Windows 用临时节目检查中日长句、假名、窄窗、宽窗和缩放。额外缩放由 Qt 环境变量模拟，未实测跨屏热插拔。

先核对 [Haruna 1.4.0 字体与字号还原](https://github.com/KDE/haruna/blob/0b66f2f193c2ef95f8cfd13b3873e6c70dce776d/src/qml/Settings/SubtitlesSettings.qml#L122-L166)（GPL-3.0-or-later）、[Konsole 25.12.3 的字体预览](https://github.com/KDE/konsole/blob/cd42390ed23b2f5b56d54644c046a2fdb32c454c/src/widgets/EditProfileDialog.cpp#L841-L856)和 [VLC 3.0.21 精简视图](https://github.com/videolan/vlc/blob/dd8bfdbabe8ae3974ca3864ad3125879f523e3a2/modules/gui/qt/main_interface.cpp#L1127-L1198)（均为 GPL-2.0-or-later），参考 [Qt 6.8.3 快捷键与焦点测试](https://github.com/qt/qtbase/blob/c07c2d5a527a644d36e7853d55132ae38921682f/tests/auto/widgets/kernel/qshortcut/tst_qshortcut.cpp#L953-L1074)（可选 GPL-3.0-only）。只采用交互和测试思路。

## 主题预设与恢复

4.5.4 的[主题页](../使用说明.md#454-主题预设与恢复)把配色、背景效果、字体和布局组合在一起。选预设保留本机图片与轮播计划。下面的亮度、额外遮罩、模糊三项依次列出。

| 预设 | 主色 | 背景调节 | 字体与字号 | 布局和播放 |
| --- | --- | --- | --- | --- |
| 虹の羽根 | 紫 | 0 / 0 / 0 | 默认、标准 | 常规、完整 |
| 桜の季節 | 樱桃红 | +8 / 5 / 1 | 宋体、较大 | 常规、完整 |
| 青空の放送室 | 蓝 | +6 / 0 / 0 | 黑体、标准 | 紧凑、完整 |
| 蓮ノ空 | 青绿 | −4 / 8 / 2 | 默认、较大 | 常规、简洁 |
| 星空ライブ | 紫罗兰 | −9 / 10 / 1 | 黑体、较大 | 紧凑、简洁 |
| Midnight Radio | 深蓝，浅色内容区 | −18 / 14 / 3 | 默认、大号 | 常规、简洁 |

[主题表](../../src/themes454.py)限定配色键和值。学习库只保存键和实际使用的外观选项。旧配置沿用原配色。手动调整预设关联选项后显示「自定义」，重启沿用调整后的值。主窗口只在主题改变时切换样式表，不重设其他窗口。固定彩羽随主题轻微调色，个人图片只应用背景调节。

「恢复全部外观默认值」会先废弃在途的选图预览，在草稿中清除选图和轮播。只有应用成功才替换已保存的配置。取消或写入失败时保留原设置。用[临时库回归](../../tests/test_appearance454.py)验证每个预设的窗口底色、提交次数、双库隔离、重启、写入失败、迟到结果，以及重置前后的图片、课程、复习记录和登录方式。

先核对 [KColorScheme 6.18.0 的颜色预览](https://github.com/KDE/kcolorscheme/blob/ba3ccfcd1b049e7b6a078765e5ef76803dde2afb/src/kcolorschememanager.cpp#L98-L132) 和 [KConfigWidgets 6.15.0 的保存测试](https://github.com/KDE/kconfigwidgets/blob/a3502de493098d692a8c87e5d1ec896c9842334f/autotests/kconfigdialog_unittest.cpp#L339-L374)（均为 LGPL-2.0-or-later）、[VS Code 1.105.1 的取消处理](https://github.com/microsoft/vscode/blob/7d842fb85a0275a4a8e4d7e040d2625abbf7f084/src/vs/workbench/contrib/themes/browser/themes.contribution.ts#L318-L381)（MIT）和 [Anki 25.02.7 的按需刷新](https://github.com/ankitects/anki/blob/98253c81cb3c4d203acec48d6eae6b488bf484d0/qt/aqt/theme.py#L224-L245)（AGPL-3.0-or-later）。只借鉴交互与测试方法，沿用本地 Qt 样式和现有彩羽素材。

## 核对方法

[背景回归](../../tests/test_appearance450.py)用临时目录与合成图检查未选择时不扫描、坏图、预览后替换、取消、重启、切库和迟到任务。目录选择使用模拟返回值。Windows 窗口另用两张渐变图核对五个横幅、节目库缩略图、失效提示和恢复。升级与发布分别见[迁移测试](../../tests/test_migrate_install.py)和[隐私检查](../../tests/test_release_check.py)。
