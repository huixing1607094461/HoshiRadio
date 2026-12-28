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

## 参考与取舍

参考 [Anki 24.11 的双向模板](https://github.com/ankitects/anki/blob/24.11/rslib/src/notetype/stock.rs#L139-L176)与[评分状态判断](https://github.com/ankitects/anki/blob/25.02.7/qt/aqt/reviewer.py#L531-L559)（[AGPL-3.0-or-later](https://github.com/ankitects/anki/blob/24.11/LICENSE)）及 [jp-mining-note 的读音题](https://github.com/arbyste/jp-mining-note/blob/54dadbea0199e3a77eea847512563bc194b1cb6f/docs/docs/cardtypes.md#L128-L145)（MIT）。只借鉴分面与核对顺序，复用现有排期和原声快照，未引入外部模板、代码或学习材料。
