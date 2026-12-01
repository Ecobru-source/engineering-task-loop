#!/usr/bin/env python3
"""技能包诊断和候选版本比较。"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path


REQUIRED = [
    "SKILL.md",
    "VERSION",
    "agents/openai.yaml",
    "references/daily-work.md",
    "references/independent-review.md",
    "references/diagnosis.md",
    "references/change-review.md",
    "references/rule-audit.md",
    "references/safe-refactor.md",
    "references/knowledge-layer.md",
    "references/knowledge-interop.md",
    "references/management.md",
    "scripts/repo_inspect.py",
    "scripts/rule_audit.py",
    "scripts/snapshot_tool.py",
    "scripts/knowledge_tool.py",
    "scripts/manage_tool.py",
    "scripts/run_evals.py",
    "evals/evals.json",
    "tests/smoke_test.py",
]
SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z.-]+))?$", re.ASCII)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_version(root: Path) -> str:
    path = root / "VERSION"
    return path.read_text(encoding="utf-8").strip() if path.is_file() else ""


def parse_version(text: str) -> tuple[int, int, int, str]:
    match = SEMVER_RE.fullmatch(text)
    if not match:
        raise ValueError(f"版本格式无效：{text or '<空>'}")
    return int(match[1]), int(match[2]), int(match[3]), match[4] or ""


def skill_files(root: Path) -> list[Path]:
    result = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in {"__pycache__", ".git"} for part in path.relative_to(root).parts) or path.suffix == ".pyc":
            continue
        result.append(path)
    return sorted(result)


def doctor(args: argparse.Namespace) -> tuple[dict[str, object], int]:
    root = Path(args.skill_root).resolve()
    missing = [relative for relative in REQUIRED if not (root / relative).is_file()]
    syntax_errors = []
    for path in (root / "scripts").glob("*.py") if (root / "scripts").is_dir() else []:
        try:
            compile(path.read_text(encoding="utf-8"), str(path), "exec")
        except SyntaxError as exc:
            syntax_errors.append(f"{path.relative_to(root)}:{exc.lineno}: {exc.msg}")
    version = read_version(root)
    version_error = None
    try:
        parse_version(version)
    except ValueError as exc:
        version_error = str(exc)
    payload = {
        "技能目录": str(root),
        "版本": version,
        "缺少文件": missing,
        "Python语法错误": syntax_errors,
        "版本错误": version_error,
        "文件数": len(skill_files(root)) if root.is_dir() else 0,
        "通过": root.is_dir() and not missing and not syntax_errors and not version_error,
    }
    return payload, 0 if payload["通过"] else 1


def compare_version(args: argparse.Namespace) -> tuple[dict[str, object], int]:
    current = Path(args.skill_root).resolve()
    candidate = Path(args.candidate_root).resolve()
    current_version = read_version(current)
    candidate_version = read_version(candidate)
    try:
        current_parsed = parse_version(current_version)
        candidate_parsed = parse_version(candidate_version)
    except ValueError as exc:
        return {"通过": False, "错误": str(exc)}, 1
    candidate_missing = [relative for relative in REQUIRED if not (candidate / relative).is_file()]
    current_map = {path.relative_to(current).as_posix(): sha256(path) for path in skill_files(current)}
    candidate_map = {path.relative_to(candidate).as_posix(): sha256(path) for path in skill_files(candidate)}
    all_names = sorted(set(current_map) | set(candidate_map))
    changed = [name for name in all_names if current_map.get(name) != candidate_map.get(name)]
    relation = "相同"
    if candidate_parsed[:3] > current_parsed[:3]:
        relation = "候选更新"
    elif candidate_parsed[:3] < current_parsed[:3]:
        relation = "候选更旧"
    elif candidate_parsed[3] != current_parsed[3]:
        relation = "预发布标识不同"
    payload = {
        "当前版本": current_version,
        "候选版本": candidate_version,
        "关系": relation,
        "候选缺少文件": candidate_missing,
        "内容不同的文件": changed,
        "可建议替换": relation == "候选更新" and not candidate_missing,
        "说明": "本命令只比较，不下载、不安装、不覆盖。",
    }
    return payload, 0 if not candidate_missing else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="技能包诊断与本地版本比较。")
    sub = parser.add_subparsers(dest="command", required=True)

    doctor_parser = sub.add_parser("doctor", help="检查技能包完整性。")
    doctor_parser.add_argument("--skill-root", default=str(Path(__file__).resolve().parent.parent), help="技能目录。")
    doctor_parser.add_argument("--json", action="store_true")

    compare = sub.add_parser("compare-version", help="比较当前包与本地候选包。")
    compare.add_argument("--skill-root", required=True)
    compare.add_argument("--candidate-root", required=True)
    compare.add_argument("--json", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "doctor":
        payload, code = doctor(args)
    else:
        payload, code = compare_version(args)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    raise SystemExit(main())
