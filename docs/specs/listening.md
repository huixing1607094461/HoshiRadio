# 听懂自评与再练

[用法](../使用说明.md#423-听懂自评与再练) · [记录和队列](../../src/listening423.py) · [对话框](../../src/listening_ui.py)

### 什么会留下记录

- 只在点选四档之一时追加历史。按当前学习库的课程标识、台词键和已保存日文定位，优先显示最近一次，同秒按写入顺序倒排。旧稿历史保留，改回原稿可继续查看。草稿不进入练习。
- 在 [today360.sqlite3](today.md) 使用可选表 `listening423(id,lesson,token,at,grade)`。课程目录标识为 20 位十六进制，句子只存 SHA-256 摘要，时间为 Unix 秒，档位为 0–3。与收藏库分开写入，保护词卡的撤销记录。恢复前核对表结构与每行，旧库没有此表也可恢复。
- 列表仅从当前学习库可定位的课程读取。合并最新档为 0 或 1 和手动标难的句子，手动选段逐句展开，同一句只列一次。不会把词卡的低分作为听懂自评。损坏的节目、重复键和无法定位的句子跳过。
- 以课程缓存音频为准，已校正的句界不再加留白。缺音时保留历史查看。播放、切句、揭晓和关闭均不评分。连续点击有短暂保护，避免上一句移出后误评下一句。

- 4.4.2 起，从[趋势与弱项](today.md#常忘词与难句趋势)也可打开无原卡的单句回听。先核对保存的原文和来源，只显示目标句；历史期的统计与当前最新档位分别显示。查看或回听不会添加自评。

### 核验

[窗口测试](../../tests/test_listening423.py)用两期同文异音检查跨期回放，手动难句、低分重合与移出，另查账号隔离、锁库重试、自动标题遮挡、改稿停播、全屏盲听与短节目切换。[备份测试](../../tests/test_today.py)覆盖旧库、恢复前快照与非法档位。

开发前核对 [Duolinting 0.1.0 的集中再练](https://github.com/VeejaLiu/duolinting/blob/6ff9815b9de6633baff04e5c45c85ed5ddc478cf/web-app/src/components/DifficultReviewStage.tsx#L61-L87)（Apache-2.0）、[Nihingo 1.0.0 的主动评价](https://github.com/tanay9098/Nihingo/blob/00fa6d0fcbedd3aa309429d2b5923e438a8d4c16/public/js/listening.js#L47-L70)（MIT）、[py-fsrs 6.3.5 的记录](https://github.com/open-spaced-repetition/py-fsrs/blob/cd21367473dc237e2e001f8b29cda8658d97a4fd/fsrs/review_log.py#L24-L47)（MIT）和 [Anki 24.11 的四档交互](https://github.com/ankitects/anki/blob/87ccd24efd0ea635558b1679614b6763e4f514eb/qt/aqt/reviewer.py#L884-L891)（AGPL-3.0-or-later）。只参考交互和记录方式，复用现有听写回放、课内定位和本地备份，不引入外部算法或资料。
