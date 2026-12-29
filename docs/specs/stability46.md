# 备份恢复与长期稳定性

[返回知识库](../README.md) · [使用说明](../使用说明.md) · [路线图](../roadmap.md#46-备份恢复与长期稳定性)

## 分库滚动备份

当前库的 `rolling460.json` 记录间隔、保留数、最近成功时间及自动包摘要。程序运行时每 30 秒判断到期与空闲条件，首次无需等待一天。保存进度后锁定当前库并后台写包，写入失败延迟 10 分钟再试。校验全部白名单条目和内容后才登记。仅轮换清单、摘要和归档标记同时匹配的普通文件，已被改动、占用或来历不明的包保留。访客导入不带计划，整库升级保留。

**分工与复用**　分开处理归档、界面与迁移测试，主审接入 [Qt 6.12.1 定时器](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/corelib/kernel/qtimer.cpp#L217-L229)（沿用 PySide6 的 LGPL 路径）。参照 [Anki 25.02.7 写后轮换](https://github.com/ankitects/anki/blob/98253c81cb3c4d203acec48d6eae6b488bf484d0/rslib/src/collection/backup.rs#L84-L108)（AGPL-3.0-or-later）和 [restic 0.18.0 分组保留](https://github.com/restic/restic/blob/d401ad6c1ec93a8fbcfcd9f6855a7a4468878ec2/cmd/restic/cmd_forget.go#L23-L33)（BSD-2-Clause）。复用本仓学习包，未移入外部源码。

**验证**　`test_rolling460`、`test_schedule460`、`test_backup_ui460`、迁移与访客导入测试覆盖同秒轮换、切库、链接、重复执行和重新打开。 主窗实测写入失败可继续操作，原包可恢复，重试成功后才轮换。空间不足使用模拟故障，未实测物理断电。
