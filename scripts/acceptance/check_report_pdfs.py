#!/usr/bin/env python3
"""Check the printed report PDFs: pages, controls, placeholders and state wording.

Run on macOS (PDFKit through osascript):
    .venv/bin/python scripts/acceptance/check_report_pdfs.py [acceptance-evidence/phase-0/p0-a2]
Exit code 0 when every file passes, 1 otherwise. The directory must hold the
`pdf/` files written from the browser; text is extracted next to them.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIR = ROOT / "acceptance-evidence" / "phase-0" / "p0-a2"
FORBIDDEN = [
    "导出 PDF", "开始新分析", "查看原始字段", "收起", "展开", "执行状态", "复制 Markdown", "打印",
    "选股策略 · 模拟盘", "个股回测", "$-", "+-%", "status", "insufficient_data",
]
EXPECTED = {
    "no_quotes": ["暂无法判断", "行情数据不可用", "暂无", "未生成技术分析"],
    "all_empty": ["暂无法判断", "行情数据不可用", "暂无"],
    "neutral_hold": ["当前信号中性", "规则信号强度50%"],
    "risk_limited": ["风险限制，暂不增加暴露"],
    "real_zero": ["卖出", "规则信号强度0%", "综合评分0/100"],
    "missing_strength": ["当前信号中性", "规则信号强度暂无"],
    "mixed": ["暂无法判断", "当前信号中性"],
}


def pdf_pages(path: Path) -> list[str | None]:
    script = Path(__file__).with_name("pdf_text.js")
    raw = subprocess.run(
        ["osascript", "-l", "JavaScript", str(script), str(path.resolve())],
        check=True, capture_output=True, text=True,
    ).stdout
    return json.loads(raw)["texts"]


def check(directory: Path) -> list[str]:
    failures: list[str] = []
    for path in sorted((directory / "pdf").glob("*.pdf")):
        name = path.stem
        _, state = name.split("-", 1)
        pages = ["" if text is None else "".join(text.split()) for text in pdf_pages(path)]
        flat = "".join(pages)
        hits = [word for word in FORBIDDEN if "".join(word.split()) in flat]
        missing = [word for word in EXPECTED[state] if "".join(word.split()) not in flat]
        blank = [index + 1 for index, page in enumerate(pages) if not page]
        if state in ("no_quotes", "all_empty") and "整体展望中性" in flat:
            hits.append("整体展望中性")
        if state in ("no_quotes", "all_empty", "missing_strength") and "规则信号强度50%" in flat:
            hits.append("50% where strength is absent")
        if state == "risk_limited" and any(word in flat for word in ("建议仓位", "目标价", "止损价")):
            hits.append("price or size level on a risk-limited decision")
        if "条证据" not in flat:
            hits.append("no evidence record")
        if hits or missing or blank:
            failures.append(f"{path.name}: forbidden={hits} missing={missing} blank_pages={blank}")
    return failures


def main() -> int:
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DIR
    failures = check(directory)
    for line in failures:
        print(line)
    print("ALL PDF TEXT CHECKS OK" if not failures else f"{len(failures)} file(s) failed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
