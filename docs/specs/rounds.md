# 分轮与续学

[返回索引](../README.md) · [学习操作](../使用说明.md#413-分轮与续学) · [每日统计](today.md) · [题型](questions.md)

## 额度和次序

4.1.3 将「学习」的每日新词量（0–999，默认 10）与每轮题数（1–999，默认 20）分开。按当天有效评分和当前队列里尚未评分的不同原形计算可接纳的新词。旧排期有间隔、以往已评、整句、语块、语法和表达不占新词额度。手动提前练习可以超出自动上限。删除后按留在库中的记录重算新词，匿名评分仍计入总次数。

- 保留仍可练的当前卡和余题顺序，空位才从其余已到期卡中补充。首次学一条例句按新学卡计，旧间隔到点的为到期卡，已评且间隔为零的到点后列为短时重练。卡片数和去重新词数可能不同。
- 已评数量不会因缩短一轮而减少。达到每轮上限后，仍有可练卡时手动开下一轮。尚未满轮但暂时没题时，短时重练到点可继续本轮。按本地零点更新日额度，保留未完成进度。

## 数据与恢复

[轮次逻辑](../../src/rounds413.py)在各自的收藏库按需创建单行 `round413`。保存设置、已评数量、剩余卡片 ID 顺序、题型、当前混合题的实际类型与版本标识。不保存题面、原声和答案可见状态。首题评分前题型只在本窗口有效。再次进入时恢复可用题并重新遮挡答案。

[评分](../../src/review354.py)在同一事务中写入排期、评分历史与轮次进度。旧窗口不能重复提交已变更的轮次。移除收藏同时剔除待答 ID。学习 ZIP 和离线升级随原库迁移，旧备份没有轮次表时使用默认设置。损坏的轮次会阻止恢复覆盖当前库。

## 撤销上次评分

4.1.4 支持[撤销并重评](../使用说明.md#414-撤销上次评分)。一次只处理最近一条，适用于学习队列和手动评分。撤销机会与当前复习页面和数据库连接绑定，不写入学习 ZIP。成功撤销或重评后的数据随学习库保留。

- `review354.grade_with_undo` 在本次评分事务中记录旧到期时间、间隔、原轮次、最新评分行与本次实际新增的重练标记。展示层另记当前搜索与自测范围。切题、新到期自动补位和混合题选择不会重复计分。
- `review354.undo_grade` 在写事务内复查连接、其他窗口写入、本连接更改、最新评分行、排期与轮次。删除精确的一条评分，只移除此评分新增的难句重练记录。保留笔记、手动标难以及更早的重练记录。原轮次恢复后换用新的版本标识，过期窗口不得重复写入。
- 撤销后停播，原题重新遮挡。重新根据有效历史计算当天统计和新词额度。调整设置、手动变更排期、删卡、切换分类、离页与换库使原撤销机会失效。若另一个窗口已写入，先重新进入复习页查看当前进度。
- 验收见[同秒评分、跨日与事务回滚](../../tests/test_undo414.py)和[撤销按钮、焦点与多账号](../../tests/test_undo_ui.py)。

## 回归与参考

4.1.4 参考 [Anki 的队列恢复](https://github.com/ankitects/anki/blob/87ccd24efd0ea635558b1679614b6763e4f514eb/rslib/src/scheduler/queue/undo.rs#L15-L54)与[精确撤销评分历史](https://github.com/ankitects/anki/blob/87ccd24efd0ea635558b1679614b6763e4f514eb/rslib/src/revlog/undo.rs#L14-L24)（AGPL-3.0-or-later）、[a-flash-deck 的过期操作测试](https://github.com/rh-id/a-flash-deck/blob/99e70c7713c25957b665cbcee97e4e0da412e778/base/src/androidTest/java/m/co/rh/id/a_flash_deck/base/repository/StudyRepositoryUndoGradeTest.java#L111-L217)（GPL-3.0-or-later）。只参考交互和验证边界，沿用现有 SQLite 排期和输入事件分派。

- [排期和额度](../../tests/test_rounds413.py)、[窗口续学和账号隔离](../../tests/test_round_ui.py)、[备份和迁移](../../tests/test_round_storage.py)、[首页口径](../../tests/test_today.py)使用合成资料和临时学习库。
- 参考 [Anki 的每日额度](https://github.com/ankitects/anki/blob/24.11/rslib/src/decks/limits.rs#L93-L123)（AGPL-3.0-or-later）、[Parley 的固定轮次](https://github.com/KDE/parley/blob/828d81d09d6a8a306ded982e6bd3dc5ab8b8e060/src/practice/sessionmanagerfixed.cpp#L30-L88)（GPL-2.0-or-later）和 [a-flash-deck 的恢复](https://github.com/rh-id/a-flash-deck/blob/99e70c7713c25957b665cbcee97e4e0da412e778/app/src/main/java/m/co/rh/id/a_flash_deck/app/provider/component/TestService.java#L301-L332)（GPL-3.0-or-later）。只借鉴区分日额度和每轮题数、恢复未完进度的交互。沿用现有本地学习库、排期和备份，未移植外部源码。
