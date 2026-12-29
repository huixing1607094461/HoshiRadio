# 絵星☆放送部项目知识库

絵星☆放送部（HoshiRadio）把日语影音节目变成可逐句回听、查词、校正和复习的材料。面向刚学完五十音的中文学习者，校对以日语原声为准。产品定位见[项目首页](../README.md)，当前基线、未决问题与验证范围见[交接进度](progress.md)。

**每版开工先读**　[项目维护约定](../AGENTS.md#每版分工与验收) · [逐版执行清单](iteration.md) · [最新交接](progress.md)。主代理按清单分工和验收，子代理开发前先查 GitHub，交付时逐项核对提交、[正式版与 Latest](构建与资源.md#正式版发布与核验)、学习资料和回退版本。

## 当前开发顺序

2026-12-29 更新。当前桌面版为 [4.6.6「软件更新与旧版迁移」](specs/updates.md)。[Windows x64 正式版](https://github.com/huixing1607094461/HoshiRadio/releases/tag/v4.6.6)首次联网，见[入门图解](first-program.md)、[构建流程](构建与资源.md#windows-x64-联网安装包)和[分发记录](distribution.md#windows-联网安装版)。全新系统与外部用户验收待完成。4.6 系列已完成内部验收，4.7 已规划。可查看[大版本范围](../AGENTS.md#开发计划)或直接查阅[50 个小版本的开发计划与验收示例](roadmap.md)。

| 版本或计划范围 | 功能 | 原计划与状态 |
| --- | --- | --- |
| 3.6.5 | 我的与邮箱账号 | 已交付测试版，个人环境已登录，待验证外部邮箱 |
| 3.6.5.1 | [个人中心与账号管理](specs/account365.md#个人中心与账号管理) | 记住登录、本机学习库隔离、访客导入和可选手机绑定 |
| 3.6.5.2 | [手机号登录与账号安全](specs/account365.md#手机号登录与换绑) | 桌面与云端已交付原账号试用，登录和换绑待真机收件验证 · [移动端接口](specs/auth3652.openapi.yaml) |
| [4.0.0–4.0.4](roadmap.md#40-开源与-windows-体验包) | 开源与 Windows 体验包 | [首个节目图解](first-program.md)及[反馈入口](../README.md#反馈问题和建议)已补齐，[源码开放范围已核对](distribution.md#源码公开范围)，Windows 包另行验收 |
| [4.1.0–4.1.5](roadmap.md#41-生词多场景与混合复习) | 生词多场景与混合复习 | 已内部验收至 [4.1.5 常忘词巩固](specs/difficult.md) |
| [4.2.0–4.2.5](roadmap.md#42-盲听听写与原声播放列表) | 盲听、听写与原声播放列表 | 已内部验收至 [4.2.5 后台播放与定时停止](specs/playlist.md#后台与定时停止) |
| [4.3.0–4.3.4](roadmap.md#43-个人日语知识库) | 个人日语知识库 | 已内部验收至 [4.3.4 跨节目对照与索引维护](specs/knowledge.md#跨节目对照与索引维护) |
| [4.4.0–4.4.3](roadmap.md#44-学习热力图与周报) | 学习热力图与周报 | 已内部验收至 [4.4.3 每周回顾与建议](specs/today.md#每周回顾与建议) |
| [4.5.0–4.5.7.1](roadmap.md#45-背景轮播与个性化) | 背景轮播与个性化 | 已内部验收至 [4.5.7.1 我的页内折叠](specs/appearance.md#我的页内折叠) |
| [4.6.0–4.6.5](roadmap.md#46-备份恢复与长期稳定性) | 备份恢复与长期稳定性 | 已内部验收至 [4.6.5 异常退出与任务恢复](specs/stability46.md#异常退出与任务恢复) |
| [4.7.0–4.7.8](roadmap.md#47-日常学习体验与听力质量) | 日常学习体验与听力质量 | 2026-12-29 制定，尚未开发 |

## 按任务查找

| 要做的事 | 先读 | 实现或验证入口 |
| --- | --- | --- |
| 组织一次迭代或补丁 | [分工与开源复用](iteration.md#分工与开源复用) · [主代理验收](iteration.md#主代理验收) | [逐版交付](iteration.md#逐版交付) · [交接记录模板](iteration.md#交接记录模板) |
| 桌面升级、视频迁移与续学验收 | [启动与升级](使用说明.md#启动与升级) · [更新和回归](构建与资源.md#更新和回归) | [课程扫描](../src/courses.py) · [学习备份](../src/archive35.py) · [续学测试](../tests/test_library.py) |
| 接手旧任务、判断能否发布 | [维护指令](../AGENTS.md) · [进度](progress.md) · [隐私检查](../AGENTS.md#隐私检查) | [变更记录](../CHANGELOG.md) · [构建与资源](构建与资源.md) |
| 4.0.0 开源准备与分发范围 | [自有源码与基础词表许可（MIT）](../LICENSE) · [第三方分发清单](distribution.md) | [发布检查工具](../scripts/check-release.py) · [隔离测试](../tests/test_release_check.py) |
| 4.0.4 便携包预检 | [内部包依赖](distribution.md#402-内部包复核) · [候选包检查](构建与资源.md#候选包检查) | [包清单](../scripts/audit_portable.py) · [首个节目](../tests/test_first_program.py) |
| 版本交接 | [升级与回退](构建与资源.md#更新和回归) · [两版资源保留](构建与资源.md#两版资源保留) · [仅在每版交付时检查 60 GiB 上限](构建与资源.md#工程空间检查) | [识别资源预览](../scripts/prune_resources.py) · [保留测试](../tests/test_prune_resources.py) |
| 企划词库、读音和检索别名 | [使用说明](使用说明.md#企划词库) · [五列格式与验收](specs/terms.md) · [来源记录](distribution.md#虹咲角色与声优) | [内置数据](../assets/terms.json) · [读取与匹配](../src/study.py) · [回归测试](../tests/test_terms.py) |
| 个人中心、账号隔离与手机绑定 | [账号规范](specs/account365.md) · [部署](构建与资源.md#365-账号部署) | [页面](../src/account_ui.py) · [切换](../src/account_flow365.py) · [本机库](../src/profiles365.py) · [认证](../src/auth365.py) · [账号测试](../tests/test_account365.py) · [切换测试](../tests/test_profiles365.py) |
| 短信试用与限流 | [部署](构建与资源.md#3652-短信试用) · [接口](specs/auth3652.openapi.yaml) | [短信函数](../supabase/functions/hoshi-bind-sms/index.ts) · [限流](../supabase/migrations/202612280001_sms_budget.sql) · [账号测试](../tests/test_auth3652.py) · [界面测试](../tests/test_account_ui3652.py) |
| 三栏精听室、全屏播放与分词 | [操作手册](使用说明.md#3621-三栏精听室) | [布局](../src/studio_layout.py) · [回归](../tests/test_studio_layout.py) |
| 整句定位、手动标难和巩固 | [智能整句与难句本](specs/sentences.md) | [整句数据](../src/sentences.py) · [精听室工具](../src/sentence_ui.py) · [测试](../tests/test_sentences.py) |
| 上下文追问、AI 用量与预算 | [3.6.2 规范](specs/context362.md) · [操作手册](使用说明.md#362-上下文追问与-ai-用量) | [追问](../src/context362.py) · [用量账本](../src/ai_usage362.py) · [专项测试](../tests/test_ai_usage362.py) |
| 首页、有效时长和每日目标 | [今日学习](specs/today.md) | [计时与统计](../src/today.py) · [桌面入口](../src/today_ui.py) · [首页测试](../tests/test_today.py) |
| 找页面入口、后台任务和保存位置 | [架构与数据流](architecture.md) | [主窗口](../src/Hasu.py) · [工作区](../src/workspace35.py) |
| 导入本地节目、排查断点或恢复进度 | [导入与续学路径](architecture.md#追踪一条本地导入与续学路径) · [下载队列与分析进度](使用说明.md#353-下载队列与分析进度) | [字幕测试](../tests/test_subtitles.py) · [课程测试](../tests/test_library.py) |
| 修正跨行翻译、讲解复用或迟到回复 | [选段精读](使用说明.md#3552-选段精读) | [选段测试](../tests/test_passage.py) |
| 排查收藏、揭晓、评分快捷键或到期时间 | [学习与生词本](使用说明.md#3543-学习与生词本) · [每日背词](使用说明.md#3541-每日背词) | [复习测试](../tests/test_review.py) |
| 搜台词、查词、下载、备份或升级 | [操作手册](使用说明.md) · [数据兼容与验证](../AGENTS.md#数据兼容与验证) | [例句](../tests/test_examples.py) · [词卡](../tests/test_words.py) · [任务](../tests/test_tasks.py) · [备份](../src/archive35.py) |
| 判断一项行为为何存在、是否已经交付 | [知识库维护约定](../AGENTS.md#项目知识库维护) · [迭代记录](../AGENTS.md#迭代记录) | [更新日志](../CHANGELOG.md) · [开发计划](../AGENTS.md#开发计划) |

## 启动和验证入口

目标环境为 Windows x64、Python 3.12 x64。当前机器也可使用 Python 3.14。先按[从源码运行](../README.md#从源码运行)中的固定脚本准备依赖和资源，打包按[Windows 打包](构建与资源.md#windows-打包)执行。以下是仓库根目录下的命令示例。启动、测试可能写入本地文件，仅在合适的开发环境运行。

| 用途 | PowerShell 命令 |
| --- | --- |
| 创建或修复环境 | `.\scripts\setup.ps1` |
| 环境检查 | `.\.venv\Scripts\python.exe scripts/check-env.py` |
| 资源检查 | `.\.venv\Scripts\python.exe scripts/resources.py --check` |
| 源码启动 | `.\scripts\run.ps1` |
| 全量测试 | `.\scripts\test.ps1` |
| 检查提交历史与 HEAD 文档链接 | `.\.venv\Scripts\python.exe scripts/check-release.py` |
| 提交前检查历史与暂存内容 | `.\.venv\Scripts\python.exe scripts/check-release.py --index` |

发布检查需在具备完整本地历史的仓库运行。脚本检查本地可达提交中的常见凭据格式与私有资料路径，按选定快照核对 Markdown 相对链接。退出码 0 表示规则未命中，1 表示有待复核项，2 表示检查未完成。仍需人工复核资源许可、个人信息、归档内容和未拉取的远端历史。

[依赖清单](../src/requirements.txt)和[资源清单](../scripts/models.json)是版本与资源校验的依据。测试中有平台与依赖跳过条件，核对实际执行、跳过及失败数量。历史版本的测试结果不能代替当前验证。

## 证据和覆盖范围

- **已确认的需求**取自明确的用户要求、已发布说明及项目约定。**观察到的行为**取自当前实现与测试断言，修改前需核对是否有产品要求。
- **计划中**仅指路线图中的候选工作。**待确认**用于需求冲突、缺少决策依据或任务尚未指定的情况。版本回顾查更新日志，当前任务只查进度页并与代码比对。
- 目前覆盖六个页面的主要关系和上表所列核心流程。下载站点适配、模型精度、外部接口质量与计费、全量字幕编辑规则及每一种旧库迁移情况未逐项建规。使用现有手册和专项测试，不从局部结论推断全系统可用。
