# 4.1.0 同词换场景

[操作说明](../使用说明.md#410-同词换场景) · [项目计划](../roadmap.md#41-生词多场景与混合复习)

## 查阅与评分

- [ReviewPage](../../src/review_ui.py) 在当前库内先筛选再按 [review354.key](../../src/review354.py) 归组。生词本按原形归集，表达、语法和语块按收藏文本归集。列表计数、下拉框和随机按钮遵循同一范围。仅剩一例时不提供换例。
- 换例先停止旧播放，再按卡片编号加载原句、义项、状态和出处。原片缺失时有存档可回听。只读操作不写入评分和排期。全部收藏仅在揭晓后可手动切换匹配例句，首页自测与正式练习不提供换例。
- 搭配复用现有 Sudachi 分词器，核对词面、边界及已有的原形、读音、词性。只截取能明确定位的原句连续片段。重复匹配、元数据冲突、超长文本或分词失败时省略搭配，不改原句，不建立新索引。
- 退出时先保存进度，确认关闭后再忽略播放器归零事件。避免退出时切回第一句并重建追问面板。

## 验收

[搭配测试](../../tests/test_collocation.py)用本地分词、点选或划词、收藏及读库验证词干与活用形。[窗口测试](../../tests/test_scene_ui.py)使用两个合成音源，核对随机选择不会重复当前卡，换例后节目、时间、原声、存档及释义一致。比较切换前后的卡片到期时间、间隔和评分历史，验证关闭后归零信号不再切句。

## 实现参考

参考 [Lute v3 的例句出处](https://github.com/LuteOrg/lute-v3/blob/933d0840aede93b3999e6017ba7f5eba5e41206d/lute/templates/term/sentences.html#L36-L50)（MIT）和 [Tatoeba 的随机候选](https://github.com/Tatoeba/tatoeba2/blob/0f5ef70a7aa1169e888a6f474d03cf3d2a36f74c/src/Model/Table/SentencesTable.php#L576-L615)（AGPL-3.0）。只借鉴交互思路，不引入外部代码或语料。沿用 [SudachiPy 0.7.0](https://github.com/WorksApplications/sudachi.rs/blob/v0.7.0/python/README.md)（Apache-2.0）处理词面与词性，无新依赖。
