# 个人日语知识库

[统一检索入口](../使用说明.md#430-统一检索) · [内存索引](../../src/knowledge430.py) · [查询和校验](../../src/examples352.py) · [窗口](../../src/example_ui.py)

## 统一检索

- 每个学习库窗口各自维护 Index。查询时按课程读取字幕、已保存的日文校正、中文、时间偏移和台词键，复用未变化的资料。恢复前和关闭时清空。索引不写磁盘，不向备份或迁移清单增加用户文件。
- 按统一字符形式保存日文与中文的检索副本。普通子串先取出现次数少的字符对应的候选行，再核对完整文字。单字、双字也可检索。词形和语法需要时使用现有分词器，原台词不变。
- 先限定节目及其版本，按资料种类交错返回，最多 300 条。同节目多版本内相同时点和相同日文的同类台词去重。各收藏卡按自身身份保留，类型分生词、语法、表达（含语块）和收藏句子。手动卡与不在库中的节目存档仅在全部节目出现。
- 每次检索读取本库卡片元数据，试听再取该条音频。定位复核课程与原句，旧收藏另验数据库身份、卡片和声音。节目变动后如不能定位，仍能试听有效存档。筛选、取消和切页会作废旧批次。已完成的检索切页后保留选中项。

## 核对方法

[检索回归](../../tests/test_knowledge430.py)以两期同名节目、同一句的多类卡片和两个库的同号卡为例，覆盖文字与语法、节目范围、改稿、去重、坏存档、旧回调和 300 条上限。[例句回归](../../tests/test_examples.py)验证首次打开窄窗口、独占锁期间保留台词以及解除后重试。

开发前核对 [Lute 3.10.3 的例句出处](https://github.com/LuteOrg/lute-v3/blob/933d0840aede93b3999e6017ba7f5eba5e41206d/lute/term/model.py#L415-L520)（MIT）、[Joplin 3.3.13 的命中片段](https://github.com/laurent22/joplin/blob/144ed593ccfd3ed4bb92e4e22046bb486cffc5b9/packages/app-desktop/plugins/GotoAnything.tsx#L547-L605)和 [Zotero 7.0.15 的范围测试](https://github.com/zotero/zotero/blob/bbf4692b99b8f92618d58dafb897f7b797a987ab/test/tests/searchTest.js#L687-L707)（后两者 AGPL-3.0 系列）。另在本地核对 [SQLite 3.50.4 的三字符分词](https://github.com/sqlite/sqlite/blob/8ed5e7365e6f12f427910188bbf6b254daad2ef6/ext/fts5/fts5_tokenize.c#L1341-L1396)（公有领域），单字和双字需要另行处理。仅借鉴来源展示与测试方法，沿用现有解析、标准库和 Sudachi。
