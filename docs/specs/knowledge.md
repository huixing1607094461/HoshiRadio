# 个人日语知识库

[统一检索入口](../使用说明.md#430-统一检索) · [内存索引](../../src/knowledge430.py) · [查询和校验](../../src/examples352.py) · [窗口](../../src/example_ui.py)

## 统一检索

- 每个学习库窗口各自维护 Index。查询时按课程读取字幕、已保存的日文校正、中文、时间偏移和台词键，复用未变化的资料。恢复前和关闭时清空。索引不写磁盘，不向备份或迁移清单增加用户文件。
- 按统一字符形式保存日文与中文的检索副本。普通子串先取出现次数少的字符对应的候选行，再核对完整文字。单字、双字也可检索。词形和语法需要时使用现有分词器，原台词不变。
- 先限定节目及其版本，按资料种类交错返回，最多 300 条。同节目多版本内相同时点和相同日文的同类台词去重。各收藏卡按自身身份保留，类型分生词、语法、表达（含语块）和收藏句子。手动卡与不在库中的节目存档仅在全部节目出现。
- 每次检索读取本库卡片元数据，试听再取该条音频。定位复核课程与原句，旧收藏另验数据库身份、卡片和声音。节目变动后如不能定位，仍能试听有效存档。筛选、取消和切页会作废旧批次。已完成的检索切页后保留选中项。

## 讲解与笔记

- [搜台词](../使用说明.md#431-讲解与笔记)按节目读取笔记本里的单句讲解与版本、选段讲解及对应译文。相同单句、正文和深度只展示一次。纯译文不算讲解。整句表中非空的手写笔记单列，收藏附带的讲解不算手写笔记。
- 位置依据是同一课里的有序台词键及当时日文。键要唯一，原文须逐句相同且连续。段前插入不影响定位。中间改字、拆合、插入或重联后存档原文不符，停用跳转。无定位记录的旧单句笔记须同时满足时段和文字唯一匹配。
- 打开前检查当前库、来源和文字。程序载入课程与媒体后再次核对，避免旧回调播放新选区。不可定位的旧记录仍能读，个人笔记可回听独立的收藏音频。没有新建用户文件或写回旧讲解。
- [回归用例](../../tests/test_knowledge431.py)包括重复句、不同讲解深度、原文和存档分离、同名课程、换库及完整回放。设计前查阅 [Readium Kotlin Toolkit 3.4.0 的位置和摘录](https://github.com/readium/kotlin-toolkit/blob/1b1f6b308a7b6f968b2bf1e66c84912879466f75/readium/shared/src/main/java/org/readium/r2/shared/publication/Locator.kt#L117-L137)（BSD-3-Clause）、[Hypothesis Client 的逐字核对](https://github.com/hypothesis/client/blob/1c9d82c8beed244d42cb2f685ae17fdf4824ad70/src/annotator/anchoring/html.ts#L65-L94)（BSD-2-Clause）和 [Zotero Reader 2.0.0 的批注检索](https://github.com/zotero/reader/blob/bd8fdb86dc88fbce38fc4496195f0b67a6643470/src/common/annotation-manager.js#L481-L511)（AGPL-3.0）。只参考行为，复用项目已有讲解格式、台词键、整句存档和播放器。

## 词形与口语关联

[含变形与口语](../使用说明.md#432-词形与口语关联)默认开启。专门查「てしまう／ちゃう」「でしまう／じゃう」时分别处理清音和浊音。每一侧支持以「う」「った」「って」「います」「いました」收尾的形式。输入动词时同时核对词干，不扩大到这个动词的所有用法。

1. 内存索引先取两侧的候选。原文优先，日文中的关联要经现有 Sudachi 分词、动词连用形、清浊音与连续词边界核对。没有可靠分词时只作文字匹配。
2. 关联词面来自对应日文，适用于台词、收藏、讲解和笔记。正文与中文仍可按字面搜索。取消勾选后普通范围停止自动语法、别名、词形和缩略扩展。语法和人名专门范围保留原规则。
3. [回归](../../tests/test_knowledge432.py)覆盖双向、同词干、禁止式和方言、半角、精确检索和跳转。只在存在实际字面时显示「それはちゃうよ」这类句子，不据此推断口语缩略。

开发前核对 [Yomitan 26.12.17.0 的动词变形](https://github.com/yomidevs/yomitan/blob/93f66dd291bf3ed82a8841ed3cc8bc12c7141f0b/ext/js/language/ja/japanese-transforms.js#L329-L357)和 [10ten 1.29.0 的清浊分支](https://github.com/birchill/10ten-ja-reader/blob/89b2f2420033f35cdd5063f646c91a8322851c34/src/background/deinflect.ts#L221-L234)（均为 GPL-3.0-or-later），另参考 [PDF.js 5.4.296 的查找开关](https://github.com/mozilla/pdf.js/blob/f56dc86014bb00c5a239680df53d2010e9aad0f8/web/pdf_find_bar.js#L49-L108)和 [Lucene 10.3.2 的双向映射测试](https://github.com/apache/lucene/blob/dadfd90b4401947f4d0387669dc94999fbb2c830/lucene/analysis/common/src/test/org/apache/lucene/analysis/synonym/TestSolrSynonymParser.java#L214-L246)（均为 Apache-2.0）。仅借鉴行为和测试思路，不引入上游代码或规则表。

## 专名和别名

- [专名搜索](../使用说明.md#433-专名和别名)从当前窗口的五列词库快照建立反查表。完整的规范化名称、读音或别名可触发扩展。人名和自定义词条至少两字，歌曲至少三字。查询候选直接来自词库，不依赖本次结果数量。
- 以企划、类别和正名区分对象。共享写法不沿别名链继续扩展。在同一处优先核对较长写法，避免「鈴原希実」中包含的「希実」被当作「楡井希実」的依据。纯共享写法在全部对象下显示，按单一对象查找则要求能区分的依据。没有额外证据的同名歌曲不推定版本。
- 先按节目和对象过滤再取前 300 条。切换对象重新查询。输入词语、范围或扩展开关变化时重置对象。词库重载后若原对象消失，先要求重新选择。普通联查仍可按原形检索，关闭扩展后可查原文。检索不改写字幕或个人词库。
- [测试](../../tests/test_knowledge433.py)涵盖候选去重、两人共名、多语言写法、对象与节目交集、失效选项、改稿跳转和第 300 条以后的匹配。开发前核对 [Wikibase REL1_45 对象与命中写法](https://github.com/wikimedia/mediawiki-extensions-Wikibase/blob/66cc5760a791f5d2b26ad0c49cfae3e80787ebe7/repo/includes/Api/SearchEntities.php#L240-L278)及 [MusicBrainz 的别名提示](https://github.com/metabrainz/musicbrainz-server/blob/4ce1fbd44e5c35a605a66fb9063833d5cff817b7/root/static/scripts/common/components/EntityLink.js#L240-L260)（均为 GPL-2.0-or-later）、[spaCy 3.8.7 的多候选测试](https://github.com/explosion/spaCy/blob/4b65aa79eeee18003be04d59ed7004ac5770f02d/spacy/tests/pipeline/test_entity_linker.py#L436-L465)（MIT）。仅参考候选与展示方法，离线实现，不引入上游词库或代码。

## 跨节目对照与索引维护

[对照入口](../使用说明.md#434-跨节目对照与索引维护)要求关键词及可定位的原句。同一批搜索里按节目组区分不同期，同组字幕版本不互配。右侧同一节目、时段、原文优先保留台词，按实际课程版本分别回听和跳转。两侧共用独立播放器，切边和关闭停原声。失配时提示核对，另一侧仍可用。

清除只针对当前库的内存缓存。后台重建扫描全部课程版本，不受检索范围和结果上限影响。扫描期间取消先令任务失效，正在读取的文件可能稍后才返回。按批次、旧索引对象、学习库与页面核对后再替换。异常缓存跳过并报告数量，全坏或重建失败保留原索引。重新构建时同时保留新旧索引，会短时占用更多内存。

[回归](../../tests/test_knowledge434.py)核对两期同名、同一期异稿、改稿后的失效侧、两侧播放字节与定位、选段、取消、账号切换以及笔记、排期和收藏快照内容。设计前参考 [Subtitle Edit 双侧控件](https://github.com/SubtitleEdit/subtitleedit/blob/aaddf57a9278bcd8b3bbdd10013ada816adc6e6e/src/ui/Features/Sync/VisualSync/VisualSyncWindow.cs#L76-L103)、[VS Code 1.100.0 的搜索取消](https://github.com/microsoft/vscode/blob/19e0f9e681ecb8e5c09d8784acaa601316ca4571/src/vs/workbench/services/search/browser/searchService.ts#L93-L119)（均为 MIT）、[Joplin 3.3.13 的索引重建](https://github.com/laurent22/joplin/blob/144ed593ccfd3ed4bb92e4e22046bb486cffc5b9/packages/lib/services/search/SearchEngine.ts#L136-L201)（AGPL-3.0-or-later）及 [calibre 8.5.0 的多来源重建测试](https://github.com/kovidgoyal/calibre/blob/f8deedd4c84d9dc34880aac80f131f11c9ceabdd/src/calibre/db/tests/fts_api.py#L133-L159)（GPLv3）。未引入外部代码或服务。

## 核对方法

[检索回归](../../tests/test_knowledge430.py)以两期同名节目、同一句的多类卡片和两个库的同号卡为例，覆盖文字与语法、节目范围、改稿、去重、坏存档、旧回调和 300 条上限。[例句回归](../../tests/test_examples.py)验证首次打开窄窗口、独占锁期间保留台词以及解除后重试。

开发前核对 [Lute 3.10.3 的例句出处](https://github.com/LuteOrg/lute-v3/blob/933d0840aede93b3999e6017ba7f5eba5e41206d/lute/term/model.py#L415-L520)（MIT）、[Joplin 3.3.13 的命中片段](https://github.com/laurent22/joplin/blob/144ed593ccfd3ed4bb92e4e22046bb486cffc5b9/packages/app-desktop/plugins/GotoAnything.tsx#L547-L605)和 [Zotero 7.0.15 的范围测试](https://github.com/zotero/zotero/blob/bbf4692b99b8f92618d58dafb897f7b797a987ab/test/tests/searchTest.js#L687-L707)（后两者 AGPL-3.0 系列）。另在本地核对 [SQLite 3.50.4 的三字符分词](https://github.com/sqlite/sqlite/blob/8ed5e7365e6f12f427910188bbf6b254daad2ef6/ext/fts5/fts5_tokenize.c#L1341-L1396)（公有领域），单字和双字需要另行处理。仅借鉴来源展示与测试方法，沿用现有解析、标准库和 Sudachi。
