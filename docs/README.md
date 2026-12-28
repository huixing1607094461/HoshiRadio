# 絵星☆放送部项目知识库

絵星☆放送部（HoshiRadio，原名莲听）把日语影音节目变成可逐句回听、查词、校正和复习的材料。面向刚学完五十音的中文学习者，校对以日语原声为准。产品定位见[项目首页](../README.md)，当前基线、未决问题与验证范围见[交接进度](progress.md)。

## 按任务查找

| 要做的事 | 先读 | 实现或验证入口 |
| --- | --- | --- |
| 桌面升级、视频迁移与续学验收 | [启动与升级](使用说明.md#启动与升级) · [更新和回归](构建与资源.md#更新和回归) | [课程扫描](../src/courses.py) · [学习备份](../src/archive35.py) · [续学测试](../tests/test_library.py) |
| 接手旧任务、判断能否发布 | [维护指令](../AGENTS.md) · [进度](progress.md) · [开发约束](rules.md) | [变更记录](../CHANGELOG.md) · [构建与资源](构建与资源.md) |
| 我的、邮箱账号与服务配置 | [账号规范](specs/account365.md) · [部署](构建与资源.md#365-账号部署) | [页面](../src/account_ui.py) · [认证](../src/auth365.py) · [测试](../tests/test_account365.py) |
| 三栏精听室、全屏播放与分词 | [操作手册](使用说明.md#3621-三栏精听室) | [布局](../src/studio_layout.py) · [回归](../tests/test_studio_layout.py) |
| 整句定位、手动标难和巩固 | [智能整句与难句本](specs/sentences.md) | [整句数据](../src/sentences.py) · [精听室工具](../src/sentence_ui.py) · [测试](../tests/test_sentences.py) |
| 上下文追问、AI 用量与预算 | [3.6.2 规范](specs/context362.md) · [操作手册](使用说明.md#362-上下文追问与-ai-用量) | [追问](../src/context362.py) · [用量账本](../src/ai_usage362.py) · [专项测试](../tests/test_ai_usage362.py) |
| 首页、有效时长和每日目标 | [今日学习](specs/today.md) | [计时与统计](../src/today.py) · [桌面入口](../src/today_ui.py) · [首页测试](../tests/test_today.py) |
| 找页面入口、后台任务和保存位置 | [架构与数据流](architecture.md) | [主窗口](../src/Hasu.py) · [工作区](../src/workspace35.py) |
| 导入本地节目、排查断点或恢复进度 | [导入与续学规范](specs/import-resume.md) | [字幕测试](../tests/test_subtitles.py) · [课程测试](../tests/test_library.py) |
| 修正跨行翻译、讲解复用或迟到回复 | [选段精读规范](specs/passage.md) | [选段测试](../tests/test_passage.py) |
| 排查收藏、揭晓、评分快捷键或到期时间 | [收藏与复习规范](specs/review.md) | [复习测试](../tests/test_review.py) |
| 搜台词、查词、下载、备份或升级 | [操作手册](使用说明.md) · [数据兼容与验证](../AGENTS.md#数据兼容与验证) | [例句](../tests/test_examples.py) · [词卡](../tests/test_words.py) · [任务](../tests/test_tasks.py) · [备份](../src/archive35.py) |
| 判断一项行为为何存在、是否已经交付 | [决策依据](decisions.md) · [迭代记录](../AGENTS.md#迭代记录) | [更新日志](../CHANGELOG.md) · [项目指令中的 3.6 计划](../AGENTS.md) |

## 启动和验证入口

目标环境为 Windows x64、Python 3.12 x64。当前机器也可使用 Python 3.14。先按[从源码运行](../README.md#从源码运行)中的固定脚本准备依赖和资源，打包按[Windows 打包](构建与资源.md#windows-打包)执行。以下是仓库根目录下的命令示例。启动、测试可能写入本地文件，仅在合适的开发环境运行。

| 用途 | PowerShell 命令 |
| --- | --- |
| 创建或修复环境 | `.\scripts\setup.ps1` |
| 环境检查 | `.\.venv\Scripts\python.exe scripts/check-env.py` |
| 资源检查 | `.\.venv\Scripts\python.exe scripts/resources.py --check` |
| 源码启动 | `.\scripts\run.ps1` |
| 全量测试 | `.\scripts\test.ps1` |

[依赖清单](../src/requirements.txt)和[资源清单](../scripts/models.json)是版本与资源校验的依据。测试中有平台与依赖跳过条件，核对实际执行、跳过及失败数量。历史版本的测试结果不能代替当前验证。

## 证据和覆盖范围

- **已确认的需求**取自明确的用户要求、已发布说明及项目约定。**观察到的行为**取自当前实现与测试断言，修改前需核对是否有产品要求。
- **计划中**仅指路线图中的候选工作。**待确认**用于需求冲突、缺少决策依据或任务尚未指定的情况。版本回顾查更新日志，当前任务只查进度页并与代码比对。
- 目前覆盖六个页面的主要关系和上表所列核心流程。下载站点适配、模型精度、外部接口质量与计费、全量字幕编辑规则及每一种旧库迁移情况未逐项建规。使用现有手册和专项测试，不从局部结论推断全系统可用。
