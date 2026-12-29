# 备份恢复与长期稳定性

[返回知识库](../README.md) · [使用说明](../使用说明.md) · [路线图](../roadmap.md#46-备份恢复与长期稳定性)

## 异常退出与任务恢复

`taskstore465.py` 用目录身份对应的 `QLockFile` 与 `QSaveFile` 更新当前学习库的 `tasks465.json`。上限 512 项、每项 16 KiB、总计 2 MiB。重复键、损坏或未知版本不会被新记录直接覆盖。`RecoveryDialog` 选中时核对一次，确认后再核对。只保留本地路径、公开节目页或来源摘要、参数和定位信息。不要上传任务文件或断点备份。

- 下载复用原先的分段响应和轨道校验。MP4 直链只留摘要与目标文件名，重新粘贴后核对。重做时新建临时目录，不挪用旧片段。
- 分析核对原片、WAV 的身份、长度、时间与首中尾样本，断点另验完整摘要和转写帧或已识别的行数。重做前将原断点按摘要存入 `中断任务备份`。中断记录与断点备份随本机整库升级复制，不加入学习 ZIP。更换目录或迁移后可能需要重新导入。
- 讲解按课程、音轨和校正后的台词核对目标。只记录本地课程前 60000 句之内的有效选择。临时输入、配对字幕原文、提示词和密钥不写入恢复记录。模型或接口变化须按新设置重新确认。

**分工与复用**　分析与测试参考 [yt-dlp 2025.12.08](https://github.com/yt-dlp/yt-dlp/blob/2025.12.08/yt_dlp/downloader/fragment.py#L178-L207)（Unlicense）和 [Transformers 4.53.3](https://github.com/huggingface/transformers/blob/v4.53.3/tests/trainer/test_trainer.py#L2962-L3055)（Apache-2.0），讲解参考 [Prefect 3.4.0](https://github.com/PrefectHQ/prefect/blob/c80e444246c8805f1dfb684267e0d88dbfcc8d38/src/prefect/cache_policies.py#L347-L375)（Apache-2.0）与 [RQ 2.3.3](https://github.com/rq/rq/blob/d5f6f57368389e25138a376799458c4be3d94815/rq/cli/cli.py#L76-L95)（BSD-2-Clause），界面参考 [HandBrake 1.9.2](https://github.com/HandBrake/HandBrake/blob/e117cfe7fca37abeec59ea4201e5d93ed7477746/win/CS/HandBrakeWPF/Helpers/QueueRecoveryHelper.cs#L36-L92)（GPL-2.0）和 [Kdenlive 25.12.0](https://github.com/KDE/kdenlive/blob/1a576d68f76ac68f314cdb2175c410fadf73e875/src/project/projectmanager.cpp#L716-L759)（GPL-3.0-only 或 KDE 认可许可）。主审复用 [Qt 6.12.1 的锁文件](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/corelib/io/qlockfile.cpp#L341-L381)（LGPL-3.0-only 等）和既有下载器，未增加外部依赖。

**验证**　`test_restart_download465`、`test_analysis465`、`test_resume_ai465`、`test_recovery_ui465` 和 `test_migrate_install` 覆盖重启、来源更换、误覆盖、重复计费提示、分库和缺失断点。外观测试在旧预览控件销毁前排队迟到消息，并等待并发的下载整理完成。 主审实窗核对直链复贴与取消。模拟两句讲解已存一句，重启和拒绝不发请求，确认后仅补另一句。单独中断写好任务的合成测试进程，另起进程找回下载与讲解两项，未发网络请求。未真断电或调用真实计费接口。原片未逐字节校验，保持元数据且只改未抽样区的情况可能漏检。

## AI 取消与重试

`NoteJobs` 对逐句任务标记等待、请求、完成、失败或取消。发送前核对窗口与本库，应用结果时再核对课程、请求序号、台词、编辑框和旧笔记。`coach355.py` 保留每句最近状态，重试须核对失败时的标识和用户选择。等待中的请求可取消，已经送达的请求即使丢弃结果也可能收费。

**分工与复用**　核心参考 [CPython 3.12.10](https://github.com/python/cpython/blob/0cc81280367df838c4b199f8f0378837165071c2/Lib/concurrent/futures/_base.py#L497-L530)（PSF-2.0）和 [Celery 5.5.3](https://github.com/celery/celery/blob/088c39c0f78b23a9cdf8d1c9e265ea64d02cfd86/celery/worker/control.py#L206-L237)（BSD-3-Clause），界面参考 [HandBrake 1.9.2](https://github.com/HandBrake/HandBrake/blob/e117cfe7fca37abeec59ea4201e5d93ed7477746/win/CS/HandBrakeWPF/ViewModels/QueueViewModel.cs#L311-L339)（GPL-2.0），测试参考 [VS Code 1.99.3](https://github.com/microsoft/vscode/blob/1.99.3/src/vs/base/test/common/async.test.ts#L21-L93)（MIT）。主审核对 [Qt 6.12.1 的取消行为](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/corelib/thread/qfutureinterface.cpp#L168-L188)（LGPL-3.0-only 等），沿用线程事件与现有串行队列，没有引入新的队列服务或复制外部代码。

**验证**　`test_note_jobs464`、`test_coach464`、`test_late464` 验证取消、失败、切库、编辑和迟到回复。五组实窗并行时外观与登录各有一次异常。原模块各自连续三轮共 90 项通过，三组并行全量通过，未确认首次异常原因。 主审模拟三句中两句失败，勾选其中一句并双击重试，只发出一次额外请求。使用模拟接口，未验证真实服务扣费与网络中止行为。

## 大节目库性能

`Index.scan` 和 `Index.programs` 复用课程摘要与音轨特征。依据文件身份、大小、纳秒修改时间等判定变化。`clear` 隔离旧任务和新库。台词索引最近使用项上限为 2048 份或 64 MiB 逻辑输入量，不代表进程内存上限。节目列表只建当前视区和邻近行的卡片，异步封面返回时核对批次。

**分工与复用**　核心参考 [CPython 3.12.10 目录枚举](https://github.com/python/cpython/blob/0cc81280367df838c4b199f8f0378837165071c2/Lib/glob.py#L150-L180)（PSF-2.0），界面参考 [Qt 6.8.3 按需取数](https://github.com/qt/qtbase/blob/c07c2d5a527a644d36e7853d55132ae38921682f/examples/widgets/itemviews/fetchmore/filelistmodel.cpp#L1-L92)（BSD-3-Clause 等），基准参考 [pyperf 2.9.0 进程计时](https://github.com/psf/pyperf/blob/2.9.0/pyperf/_process_time.py#L60-L93)（MIT）。复用 `scandir` 和既有节目卡，无新增依赖。

**验证**　主审补测并修正末行缩放时旧滚动范围限制新位置。`test_shelf463`、`test_performance463` 覆盖滚动、定位、变更和切库。[基准脚本](../../scripts/benchmark463.py) 可在 Windows 下用项目解释器运行，参数 `--baseline` 指向可信旧源码目录。每组同一合成库 500 期 × 60 句，交替三轮，搜索「星空」核对 100 处命中。最终两组共六轮中位数如下，单位为毫秒。

| 操作 | 4.6.2 | 4.6.3 |
| --- | ---: | ---: |
| 新进程到首页 | 2926 | 1939 |
| 节目库首屏 | 2834 | 92 |
| 进入搜台词 | 506 | 46 |
| 首次搜索 | 859 | 487 |
| 重复搜索 | 356 | 123 |
| 重开节目库 | 1619 | 88 |

早期焦点修复中的一组首搜曾从 781 增至 890 毫秒。未清操作系统缓存，机器负载会影响结果。 最终六轮节目顺序、命中位置与首尾试听结果一致。仅测 Windows 源码新进程。极端原地改写并还原同一大小和时间可能无法识别。

## 缓存清理预览

`cache462.scan` 识别完整音轨、正式台词和匹配的已完成断点。OCR 断点还要核对当前库下载媒体的身份与参数，非主用的字幕必须与主用内容逐字节一致。`clean` 从当前库重新推导路径，核对选择、文件身份、摘要与占用状态，排除链接、附加流和跨课程引用。仅清理确认项。窗口折叠取消扫描，清理期间阻止换库，备份定时检查避开扫描。与交接后工程大小检查相互独立。

**分工与复用**　逻辑、界面和兼容测试分别参考 [huggingface_hub 0.34.4 缓存计划](https://github.com/huggingface/huggingface_hub/blob/84a92a92c24b7755963ab4195bf2c8b4129c911f/src/huggingface_hub/utils/_cache_manager.py#L417-L492)（Apache-2.0）、[Kdenlive 25.12.0 选择与确认](https://github.com/KDE/kdenlive/blob/1a576d68f76ac68f314cdb2175c410fadf73e875/src/project/dialogs/temporarydata.cpp#L678-L713)（GPL-3.0-only 或 KDE 认可许可）和 [pip 25.3 选择性清理测试](https://github.com/pypa/pip/blob/25.3/tests/functional/test_cache.py#L336-L360)（MIT）。主审复核 [Qt 的列表视图](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/widgets/itemviews/qlistview.cpp#L305)，复用现有模块，无新依赖。

**验证**　`test_cache462`、`test_storage_ui462`、`test_protection462` 覆盖硬链接、附加流、旧课、繁忙拦截和独立账号。 实测只勾一项时另一份原样保留，取消不清理。重搜、续学、回听和模拟转写、字幕续跑通过。只在合成学习库执行清理。

## 旧库恢复与回退

`archive35.preview` 在临时目录验证文件清单、格式和数据，记录当前库、归档身份和目标内容。`restore` 复验后保留快照，在同卷暂存原件，用 `.recover461.json` 记录恢复范围，逐项核对写入。遇到异常立即回退。重启或登录打开新库先执行 `recover`，遇到内容冲突、异常标记或数据库忙时保留现场并拒绝写入。迁移遇到待恢复标记时停止。未识别的临时文件不自动删除。

**分工与复用**　归档、界面和历史兼容分别验证，主审增加启动、切库与退出保护。参考 [Anki 25.02.7 恢复交互](https://github.com/ankitects/anki/blob/98253c81cb3c4d203acec48d6eae6b488bf484d0/qt/aqt/main.py#L453-L488)（AGPL-3.0-or-later）、[restic 0.18.1 预览测试](https://github.com/restic/restic/blob/v0.18.1/internal/restorer/restorer_test.go#L1266-L1347)（BSD-2-Clause）与 [Qt 6.12.1 文件提交](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/corelib/io/qsavefile.cpp#L380-L411)（LGPL-3.0-only 等）。继续使用本仓归档格式和原件回退，无新增依赖。

**验证**　`test_legacy461` 以 3.6.5.2 的 `b2ee969` 结构合成课程、笔记、校正、收藏、音频、排期与统计，核对新库的分轮进度和听懂记录。`test_recovery461`、`test_restore_ui461`、`test_startup461` 验证损坏和换包、恢复中断与阻止旧窗口回写。 修复进度窗取消按钮被禁用的问题。实窗核对取消、确认、快照与回退。中断采用故障注入，未用真实资料执行恢复或物理断电。

## 分库滚动备份

当前库的 `rolling460.json` 记录间隔、保留数、最近成功时间及自动包摘要。程序运行时每 30 秒判断到期与空闲条件，首次无需等待一天。保存进度后锁定当前库并后台写包，写入失败延迟 10 分钟再试。校验全部白名单条目和内容后才登记。仅轮换清单、摘要和归档标记同时匹配的普通文件，已被改动、占用或来历不明的包保留。访客导入不带计划，整库升级保留。

**分工与复用**　分开处理归档、界面与迁移测试，主审接入 [Qt 6.12.1 定时器](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/corelib/kernel/qtimer.cpp#L217-L229)（沿用 PySide6 的 LGPL 路径）。参照 [Anki 25.02.7 写后轮换](https://github.com/ankitects/anki/blob/98253c81cb3c4d203acec48d6eae6b488bf484d0/rslib/src/collection/backup.rs#L84-L108)（AGPL-3.0-or-later）和 [restic 0.18.0 分组保留](https://github.com/restic/restic/blob/d401ad6c1ec93a8fbcfcd9f6855a7a4468878ec2/cmd/restic/cmd_forget.go#L23-L33)（BSD-2-Clause）。复用本仓学习包，未移入外部源码。

**验证**　`test_rolling460`、`test_schedule460`、`test_backup_ui460`、迁移与访客导入测试覆盖同秒轮换、切库、链接、重复执行和重新打开。 主窗实测写入失败可继续操作，原包可恢复，重试成功后才轮换。空间不足使用模拟故障，未实测物理断电。
