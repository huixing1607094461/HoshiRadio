# 软件更新与旧版迁移

[知识库](../README.md) · [首个节目](../first-program.md) · [构建与资源](../构建与资源.md#windows-x64-联网安装包)

2026-12-29，4.6.6 测试版。4.6.5 及以前的程序没有检查入口，请先从[本项目 Releases](https://github.com/huixing1607094461/HoshiRadio/releases) 下载 Windows x64 EXE。

## 学习者操作

1. 在「我的」展开「软件更新」，点「检查更新」。可查看新版说明、包大小和进度。关闭折叠栏后，后台操作仍会继续。
2. 如有需要，勾选「启动时自动检查更新」。启用时立即检查，之后距上次成功检查满 24 小时才在启动时再查。另勾「发现新版后自动下载」才会后台下载。默认均关闭，退出程序后没有后台巡检。
3. 有新版时「我的」显示红点。点「稍后」仅隐藏这个版本的提醒。检查或下载可以取消，未完成的 EXE 重试时从头下载。已完成的安装包可在下次检查时重新验证并复用。首次安装运行组件另有断点续传。
4. 安装前暂停播放、关闭练习并等待任务结束。点「安装更新」后需确认，保存进度并正常退出才会打开新版安装器。初次使用新版需联网准备运行组件，请留足空间。
5. 联网版首次启动时核对建议的旧目录。点击「备份并迁移…」，选独立备份位置，再确认。可选择沿用自动检查和下载偏好。多份不明确的旧库或便携版请手动选。旧版账号凭据不会复制，识别资源在下一页可从旧版单独导入。
6. 用新版核对首页续学、笔记与原声。桌面快捷方式按版本区分，需要时在欢迎页勾选。要回退时关闭新版，从原目录打开旧版。两边的学习进度各自保存，不自动合并。已有新版学习库时不触发覆盖。

## 实现和边界

- [服务](../../src/update_service.py)匿名读取[原仓库的 GitHub Releases 列表](https://docs.github.com/en/rest/releases/releases#list-releases)，最多取最近 30 条。跳过草稿，包含当前项目的预发行版。只接受 `vX.Y.Z` 或 `vX.Y.Z.N`，按数字比较。目标附件必须唯一，名为 `HoshiRadio-<版本>-Windows-x64.exe`。限制元数据 2 MiB、附件 256 MiB。缺失摘要或附件时不回落到旧包。
- 使用原仓库固定 HTTPS 地址，重定向只允许指定 GitHub 附件主机。下载临时文件完整核对字节数和 GitHub 提供的 SHA-256 后才放入缓存。摘要校验不能替代独立签名，当前安装包未签名，不会静默执行。
- [更新界面](../../src/update_ui.py)在工作线程处理网络，版本说明按纯文本显示。程序目录的 `.updates/settings.json` 仅保存开关、检查时间和延后提醒的版本，不保存安装授权、地址或摘要。各学习库共用，更新请求不包含账号、课程、设置或学习内容。
- [安装交接](../../src/update_install.py)复用学习备份的空闲检查与账号切换的保存检查。在确认后锁定文件并复核摘要。旧进程只传本地来源目录提示。[欢迎页](../../src/portable_ui.py)重新检查同级程序、版本标记和目录关系。新目录为空且存在可用旧库时才建议迁移。不会按环境变量直接搬库。
- 参考 Arke 固定提交的[版本和更新源](https://github.com/Koimsurai/Arke/blob/00edfa5389300ec144a1b2aa86dfda242087c554/crates/app/src/update.rs#L5-L21)、[后台更新](https://github.com/Koimsurai/Arke/blob/00edfa5389300ec144a1b2aa86dfda242087c554/crates/app/src/update_quiet.rs#L5-L25)、[签名边界](https://github.com/Koimsurai/Arke/blob/00edfa5389300ec144a1b2aa86dfda242087c554/crates/app/src/update_sig.rs#L5-L13)和[界面状态](https://github.com/Koimsurai/Arke/blob/00edfa5389300ec144a1b2aa86dfda242087c554/crates/app/src/workspace/update_page.rs#L406-L473)。其许可为 AGPL-3.0-only，另有 [NOTICE](https://github.com/Koimsurai/Arke/blob/00edfa5389300ec144a1b2aa86dfda242087c554/NOTICE)。仅参考交互和步骤，独立使用 Python 标准库、PySide6 和已有安装迁移流程，未引入 Arke 代码、素材、依赖或签名密钥。

## 验收例子

- 默认启动不检查。开启时立即检查，同一天重开不重复。手动检查不受间隔限制。失败可重试，退出时停止本窗口的更新任务。
- 4.6.9.1 可以发现 4.6.10。草稿、较旧版本、摘要缺失、伪装地址和不完整文件不会启动。确认过程中新增任务、安装前文件变化或无法保存时保留旧窗口。
- 在隔离用户目录中使用合成资料和真实安装器，核对正常退出、旧库与独立备份仍在、迁移后可重开。不得拿真实学习资料做测试样本。
- 对应[服务测试](../../tests/test_update_service.py)、[界面测试](../../tests/test_update_ui.py)、[交接测试](../../tests/test_update_install.py)和[迁移测试](../../tests/test_portable_ui.py)。
