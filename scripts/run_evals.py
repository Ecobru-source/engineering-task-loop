#!/usr/bin/env python3
"""检查行为评测样本的结构；不调用模型，也不修改项目。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


REQUIRED = {"name", "mode", "request", "expected", "forbidden"}
ALLOWED_MODES = {"日常执行", "故障诊断", "变更复核", "规则体检", "结构整理", "知识维护", "技能包管理"}


def validate(path: Path) -> tuple[list[str], int]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    errors: list[str] = []
    if payload.get("schemaVersion") != 1:
        errors.append("schemaVersion 必须为 1")
    cases = payload.get("cases")
    if not isinstance(cases, list) or not cases:
        return ["cases 必须是非空数组"], 0
    names = set()
    for index, case in enumerate(cases, 1):
        if not isinstance(case, dict):
            errors.append(f"第 {index} 项不是对象")
            continue
        missing = REQUIRED - set(case)
        if missing:
            errors.append(f"第 {index} 项缺少：{', '.join(sorted(missing))}")
        name = case.get("name")
        if name in names:
            errors.append(f"样本名称重复：{name}")
        names.add(name)
        if case.get("mode") not in ALLOWED_MODES:
            errors.append(f"模式无效：{case.get('mode')}")
        if not isinstance(case.get("request"), str) or not case.get("request", "").strip():
            errors.append(f"{name or index} 缺少真实请求")
        for key in ["expected", "forbidden"]:
            value = case.get(key)
            if not isinstance(value, list) or not value or not all(isinstance(item, str) and item.strip() for item in value):
                errors.append(f"{name or index} 的 {key} 必须是非空字符串数组")
    return errors, len(cases)


def main() -> int:
    parser = argparse.ArgumentParser(description="验证工程任务闭环的行为样本结构。")
    parser.add_argument("--evals", default=str(Path(__file__).resolve().parent.parent / "evals" / "evals.json"))
    args = parser.parse_args()
    path = Path(args.evals).resolve()
    errors, count = validate(path)
    print(json.dumps({"样本数": count, "错误": errors, "通过": not errors}, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    raise SystemExit(main())
