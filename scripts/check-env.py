"""Verify the interpreter used for HoshiRadio source runs."""
import importlib.util
import sys
SUPPORTED = ((3, 12), (3, 14))
def main():
    actual = sys.version_info[:2]
    if actual not in SUPPORTED:
        print(f"HoshiRadio 需要 Python 3.12 或 3.14，当前是 {actual[0]}.{actual[1]}。", file=sys.stderr)
        return 2
    if importlib.util.find_spec("PySide6") is None:
        print("当前仓库环境缺少 PySide6。请运行 .\\scripts\\setup.ps1。", file=sys.stderr)
        return 3
    try:
        from PySide6.QtCore import qVersion
        version = qVersion()
    except Exception as exc:
        print(f"PySide6 无法加载：{type(exc).__name__}。请运行 .\\scripts\\setup.ps1。", file=sys.stderr)
        return 4
    print(f"HoshiRadio environment OK · Python {actual[0]}.{actual[1]} · PySide6 {version}")
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
