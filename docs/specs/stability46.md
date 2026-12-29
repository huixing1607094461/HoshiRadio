# 备份恢复与长期稳定性

[返回知识库](../README.md) · [使用说明](../使用说明.md) · [路线图](../roadmap.md#46-备份恢复与长期稳定性)

## 旧库恢复与回退

`archive35.preview` 在临时目录验证文件清单、格式和数据，记录当前库、归档身份和目标内容。`restore` 复验后保留快照，在同卷暂存原件，用 `.recover461.json` 记录恢复范围，逐项核对写入。遇到异常立即回退。重启或登录打开新库先执行 `recover`，遇到内容冲突、异常标记或数据库忙时保留现场并拒绝写入。迁移遇到待恢复标记时停止。未识别的临时文件不自动删除。

**分工与复用**　归档、界面和历史兼容分别验证，主审增加启动、切库与退出保护。参考 [Anki 25.02.7 恢复交互](https://github.com/ankitects/anki/blob/98253c81cb3c4d203acec48d6eae6b488bf484d0/qt/aqt/main.py#L453-L488)（AGPL-3.0-or-later）、[restic 0.18.1 预览测试](https://github.com/restic/restic/blob/v0.18.1/internal/restorer/restorer_test.go#L1266-L1347)（BSD-2-Clause）与 [Qt 6.12.1 文件提交](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/corelib/io/qsavefile.cpp#L380-L411)（LGPL-3.0-only 等）。继续使用本仓归档格式和原件回退，无新增依赖。

**验证**　`test_legacy461` 以 3.6.5.2 的 `b2ee969` 结构合成课程、笔记、校正、收藏、音频、排期与统计，核对新库的分轮进度和听懂记录。`test_recovery461`、`test_restore_ui461`、`test_startup461` 验证损坏和换包、恢复中断与阻止旧窗口回写。 修复进度窗取消按钮被禁用的问题。实窗核对取消、确认、快照与回退。中断采用故障注入，未用真实资料执行恢复或物理断电。

## 分库滚动备份

当前库的 `rolling460.json` 记录间隔、保留数、最近成功时间及自动包摘要。程序运行时每 30 秒判断到期与空闲条件，首次无需等待一天。保存进度后锁定当前库并后台写包，写入失败延迟 10 分钟再试。校验全部白名单条目和内容后才登记。仅轮换清单、摘要和归档标记同时匹配的普通文件，已被改动、占用或来历不明的包保留。访客导入不带计划，整库升级保留。

**分工与复用**　分开处理归档、界面与迁移测试，主审接入 [Qt 6.12.1 定时器](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/corelib/kernel/qtimer.cpp#L217-L229)（沿用 PySide6 的 LGPL 路径）。参照 [Anki 25.02.7 写后轮换](https://github.com/ankitects/anki/blob/98253c81cb3c4d203acec48d6eae6b488bf484d0/rslib/src/collection/backup.rs#L84-L108)（AGPL-3.0-or-later）和 [restic 0.18.0 分组保留](https://github.com/restic/restic/blob/d401ad6c1ec93a8fbcfcd9f6855a7a4468878ec2/cmd/restic/cmd_forget.go#L23-L33)（BSD-2-Clause）。复用本仓学习包，未移入外部源码。

**验证**　`test_rolling460`、`test_schedule460`、`test_backup_ui460`、迁移与访客导入测试覆盖同秒轮换、切库、链接、重复执行和重新打开。 主窗实测写入失败可继续操作，原包可恢复，重试成功后才轮换。空间不足使用模拟故障，未实测物理断电。
