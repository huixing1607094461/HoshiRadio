# 练习题型

[返回索引](../README.md) · [学习操作](../使用说明.md#411-基础题型) · [同词换例](scenes.md)

## 基础题型

4.1.1 将题型放在「学习」页。沿用原队列和例句 ID。题型选择保留在页面实例中，不建新卡或同步选择。[题面逻辑](../../src/review354.py)只从本地收藏快照取值，[窗口](../../src/review_ui.py)负责遮挡、揭晓、播放和评分。

| 题型 | 揭晓前 | 自行核对 |
| --- | --- | --- |
| 日译中 | 收藏时的词形或整句日文 | 词义或中文字幕 |
| 中译日 | 词义或中文字幕 | 收藏词形或整句日文 |
| 读音 | 含汉字的日语词面 | 已保存的假名 |

- 翻译方向不互换字段。缺失、占位、题面直接包含答案等情况说明原因，退回文字自测。纯假名词、读音不可靠或已显示答案的词不出读音题。这里只做格式与重合检查，译文和读音是否准确仍需学习者核对。
- 三种题型揭晓前隐藏来源、原声及答案提示。切换题型停播并重新遮挡，切页返回也要重新揭晓。默认练习保留已有原声入口。
- 揭晓前不接受评分。揭晓后单次数字键只更新当前例句。回归见[题面与降级](../../tests/test_question_types.py)和[窗口与快捷键](../../tests/test_question_ui.py)。

## 听音、挖空与混合

4.1.2 在同一菜单追加三种选择，操作见[听音和混合练习](../使用说明.md#412-听音挖空与混合练习)。

- 听音只读当前卡的存档 WAV，检查基本结构、帧数、采样率和尾帧。题面禁用原片、来源和视频，揭晓后先列整句中文。只有原句就是收藏词时才允许词义代替缺失的整句译文。播放失败可切换文字题。音频格式检查无法判断是否静音或内容是否匹配。
- 挖空和换例搭配共用本地分词定位。词面必须唯一、词界与元数据相容，留有实质上下文。检查原形、读音及规范写法是否仍会透露答案。只替换原句的一段，统一显示「＿＿＿」，不改收藏原文，不自动打分。
- 混合只从当前卡可做的五种专项题型中选择。保留当前卡 ID 与实际题型，定时刷新时仅在题目等同的情况下保持已揭晓状态。原条件失效时重新出题并遮挡，成功评分后释放本次选择。
- 验收用合成整句、缺失原片、损坏存档、无法切分的词和延后到期的另一例句。验证重听与停播、提示与答案分离、题型切换后只写入当前卡的一条评分。

## 参考与取舍

4.1.2 参考 [OmniLingo 的多题型与重听](https://github.com/omnilingo/omnilingo/blob/ff9bdafcdab5fc83460210d62e4b52aa72e01357/README.md#L20-L37)（AGPL-3.0）、[Anki 的分面回听](https://github.com/ankitects/anki/blob/24.11/qt/aqt/reviewer.py#L72-L79)（AGPL-3.0-or-later）及 [genanki 挖空模板](https://github.com/kerrickstaley/genanki/blob/73f1debfd74d25245403186d52a093e6d846da41/genanki/builtin_models.py#L124-L146)（MIT）。沿用本地播放器、原词定位和逐例排期，不导入外部卡库、模板或代码。

参考 [Anki 24.11 的双向模板](https://github.com/ankitects/anki/blob/24.11/rslib/src/notetype/stock.rs#L139-L176)与[评分状态判断](https://github.com/ankitects/anki/blob/25.02.7/qt/aqt/reviewer.py#L531-L559)（[AGPL-3.0-or-later](https://github.com/ankitects/anki/blob/24.11/LICENSE)）及 [jp-mining-note 的读音题](https://github.com/arbyste/jp-mining-note/blob/54dadbea0199e3a77eea847512563bc194b1cb6f/docs/docs/cardtypes.md#L128-L145)（MIT）。只借鉴分面与核对顺序，复用现有排期和原声快照，未引入外部模板、代码或学习材料。
