"""Small local-only AI usage and budget dialog."""
from PySide6.QtWidgets import QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QVBoxLayout
from design import button, label


class UsageDialog(QDialog):
    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.store = store
        self.setWindowTitle('AI 用量与预算')
        self.resize(700, 520)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(12)
        root.addWidget(label('AI 用量与预算', 'title'))
        hint = QLabel('只记录本机请求的时间、功能、节目、成功状态和服务返回的 token 数。不会记录台词、回答、接口地址或密钥。')
        hint.setWordWrap(True)
        hint.setStyleSheet('color:#686987')
        root.addWidget(hint)
        form = QFormLayout()
        self.price = QLineEdit()
        self.price.setPlaceholderText('0')
        self.price.setToolTip('按服务商报价填写，单位为元 / 100 万 tokens。留空或填 0 时不估算费用。')
        self.budget = QLineEdit()
        self.budget.setPlaceholderText('0')
        self.budget.setToolTip('月预算提示，单位为元。只在本机显示，不会发送给服务商。')
        form.addRow('估算单价（元 / 百万 tokens）', self.price)
        form.addRow('月预算（元）', self.budget)
        root.addLayout(form)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setStyleSheet('QPlainTextEdit{padding:10px;background:#f6f6fc;border:none;border-radius:10px}')
        root.addWidget(self.output, 1)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(button('刷新', self.refresh, 'ghost'))
        buttons.addWidget(button('保存设置', self.save, 'go'))
        buttons.addWidget(button('关闭', self.accept))
        root.addLayout(buttons)
        self.refresh()

    def refresh(self):
        report = self.store.report()
        self.price.setText(str(self.store.setting('price_per_million')))
        self.budget.setText(str(self.store.setting('budget_monthly')))
        rows = report['month_rows']
        lines = [
            f"本日 {report['day']}  ·  {report['day_tokens']:,} tokens  ·  估算 {report.get('day_estimate', 0):.4f} 元",
            f"本月 {report['month']}  ·  {report['month_tokens']:,} tokens  ·  估算 {report['month_estimate']:.4f} 元",
            f"成功但未返回用量 {report['month_unknown']} 次  ·  失败 {report['month_failed']} 次",
        ]
        if report['budget'] > 0:
            lines.append(f"月预算 {report['budget']:.2f} 元  ·  仅按本机估算提醒，不代表服务商账单")
            if report['month_estimate'] >= report['budget']:
                lines.append('已达到或超过月预算，请检查服务商账单和后续请求。')
        lines.append('')
        lines.append('本月按节目与功能')
        if rows:
            lines.extend(f'· {program} / {feature}  ·  成功 {success} / 请求 {count}  ·  {tokens:,} tokens'
                         + (f'  ·  未返回 {unknown}  ·  失败 {failed}' if unknown or failed else '')
                         for program, feature, count, success, tokens, unknown, failed, _ in rows)
        else:
            lines.append('· 暂无记录')
        self.output.setPlainText('\n'.join(lines))

    def save(self):
        try:
            price = float(self.price.text().strip() or 0)
            budget = float(self.budget.text().strip() or 0)
            if price < 0 or budget < 0:
                raise ValueError
            self.store.configure(price, budget)
            self.refresh()
        except (ValueError, TypeError, OSError):
            self.output.setPlainText('请输入不小于 0 的数字。')
