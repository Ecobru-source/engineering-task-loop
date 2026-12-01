#!/usr/bin/env python3
"""只读获取 Git 改动摘要和结构整理所需的历史证据。"""

from __future__ import annotations

import argparse
import collections
import itertools
import json
import re
import subprocess
import sys
from pathlib import Path


FIX_RE = re.compile(r"(?:\bfix(?:ed|es)?\b|\bbug\b|\brevert\b|修复|回退|纠正)", re.IGNORECASE)
NOISE_NAMES = {
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "poetry.lock",
    "Cargo.lock",
}
NOISE_PARTS = {"node_modules", "dist", "build", "Library", "Temp", "Logs", "Obj"}


def run_git(project: Path, args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", "-c", "core.quotepath=false", "-c", "i18n.logOutputEncoding=utf-8", "-C", str(project), *args],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if check and result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip() or "Git 命令失败"
        raise SystemExit(message)
    return result


def require_repo(project: Path) -> None:
    if not project.is_dir():
        raise SystemExit(f"项目目录不存在：{project}")
    result = run_git(project, ["rev-parse", "--is-inside-work-tree"], check=False)
    if result.returncode != 0 or result.stdout.strip() != "true":
        raise SystemExit(f"不是 Git 工作区：{project}")


def parse_numstat(text: str) -> tuple[int, int, int]:
    additions = deletions = binary_files = 0
    for line in text.splitlines():
        parts = line.split("\t", 2)
        if len(parts) < 3:
            continue
        if parts[0] == "-" or parts[1] == "-":
            binary_files += 1
            continue
        additions += int(parts[0])
        deletions += int(parts[1])
    return additions, deletions, binary_files


def diff_section(project: Path, revision: list[str], path: str | None) -> dict[str, object]:
    suffix = ["--", path] if path else ["--"]
    prefix = ["diff", "--no-ext-diff", "--no-textconv"]
    patch = run_git(project, prefix + ["--unified=0"] + revision + suffix).stdout
    names = run_git(project, prefix + ["--name-status", "-z"] + revision + suffix).stdout.split("\0")
    files = []
    cursor = 0
    while cursor < len(names) and names[cursor]:
        status = names[cursor]
        record = {"状态": status, "路径": names[cursor + 1]}
        cursor += 2
        if status.startswith(("R", "C")):
            record["原路径"] = record["路径"]
            record["路径"] = names[cursor]
            cursor += 1
        files.append(record)
    numstat = run_git(project, prefix + ["--numstat"] + revision + suffix).stdout
    additions, deletions, binaries = parse_numstat(numstat)
    return {"文件": files, "新增行": additions, "删除行": deletions,
            "二进制文件数": binaries,
            "改动块数": sum(line.startswith("@@") for line in patch.splitlines())}


def inspect_diff(args: argparse.Namespace) -> dict[str, object]:
    project = Path(args.project).resolve()
    require_repo(project)
    if args.staged and args.base:
        raise SystemExit("--staged 与 --base 不能同时使用")

    # 显式分支范围只检查提交差异，不混入本地未提交文件。
    if args.base:
        base = run_git(project, ["rev-parse", "--verify", "--end-of-options", args.base + "^{commit}"]).stdout.strip()
        sections = {"分支差异": diff_section(project, [f"{base}...HEAD"], args.path)}
    elif args.staged:
        sections = {"暂存区": diff_section(project, ["--cached"], args.path)}
    else:
        sections = {"暂存区": diff_section(project, ["--cached"], args.path),
                    "未暂存": diff_section(project, [], args.path)}
    untracked = []
    if not args.base and not args.staged:
        suffix = ["--", args.path] if args.path else ["--"]
        untracked = [p for p in run_git(project, ["ls-files", "--others", "--exclude-standard", "-z"] + suffix).stdout.split("\0") if p]
    by_path = {}
    for section in sections.values():
        for record in section["文件"]:
            by_path[record["路径"]] = record
    files = list(by_path.values())
    additions = sum(s["新增行"] for s in sections.values())
    deletions = sum(s["删除行"] for s in sections.values())
    binary_files = sum(s["二进制文件数"] for s in sections.values())

    return {
        "项目": str(project),
        "范围": "暂存区" if args.staged else (f"{args.base}...HEAD" if args.base else "未提交改动"),
        "路径限制": args.path,
        "文件数": len(files),
        "新增行": additions,
        "删除行": deletions,
        "二进制文件数": binary_files,
        "改动块数": sum(s["改动块数"] for s in sections.values()),
        "分区": sections,
        "统计口径": "文件数按路径去重；行数和改动块数为分区合计，不是相对 HEAD 的净变化；未跟踪内容不计入行数。",
        "文件": files,
        "未跟踪文件": untracked,
        "无改动": not files and not untracked,
    }


def is_noise(path_text: str) -> bool:
    path = Path(path_text)
    return path.name in NOISE_NAMES or any(part in NOISE_PARTS for part in path.parts)


def parse_history(text: str) -> list[tuple[str, str, list[str]]]:
    commits: list[tuple[str, str, list[str]]] = []
    current_hash = current_subject = ""
    current_files: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if "\x1f" in line:
            if current_hash:
                commits.append((current_hash, current_subject, current_files))
            current_hash, current_subject = line.split("\x1f", 1)
            current_files = []
        elif line and current_hash and not is_noise(line):
            current_files.append(line)
    if current_hash:
        commits.append((current_hash, current_subject, current_files))
    return commits


def inspect_history(args: argparse.Namespace) -> dict[str, object]:
    project = Path(args.project).resolve()
    require_repo(project)
    command = [
        "log",
        "--no-merges",
        f"--since={args.days} days ago",
        "--format=%H%x1f%s",
        "--name-only",
    ]
    if args.path:
        command.extend(["--", args.path])
    commits = parse_history(run_git(project, command).stdout)

    churn: collections.Counter[str] = collections.Counter()
    fixes: collections.Counter[str] = collections.Counter()
    cochange: collections.Counter[tuple[str, str]] = collections.Counter()
    skipped_bulk = 0
    for _, subject, files in commits:
        unique = sorted(set(files))
        churn.update(unique)
        if FIX_RE.search(subject):
            fixes.update(unique)
        if len(unique) > args.max_files_per_commit:
            skipped_bulk += 1
            continue
        cochange.update(itertools.combinations(unique, 2))

    return {
        "项目": str(project),
        "时间窗口天数": args.days,
        "路径限制": args.path,
        "提交数": len(commits),
        "跳过的大提交数": skipped_bulk,
        "文件变更频次": [{"路径": path, "次数": count} for path, count in churn.most_common(30)],
        "修复类提交线索": [{"路径": path, "次数": count} for path, count in fixes.most_common(30)],
        "共同变化线索": [
            {"路径": [left, right], "次数": count}
            for (left, right), count in cochange.most_common(30)
        ],
        "说明": "提交信息和共同变化只能作为候选证据，必须结合源码、测试和项目规则判断。",
    }


def render_markdown(payload: dict[str, object]) -> str:
    lines = ["# 仓库检查结果", ""]
    for key, value in payload.items():
        if isinstance(value, (list, dict)):
            lines.append(f"## {key}")
            lines.append("```json")
            lines.append(json.dumps(value, ensure_ascii=False, indent=2))
            lines.append("```")
        else:
            lines.append(f"- {key}：{value}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="只读检查 Git 改动与历史证据。")
    sub = parser.add_subparsers(dest="command", required=True)

    diff = sub.add_parser("diff", help="汇总当前改动。")
    diff.add_argument("--project", default=".", help="Git 项目根目录。")
    diff.add_argument("--staged", action="store_true", help="只检查暂存区。")
    diff.add_argument("--base", help="检查该基准与 HEAD 的分支差异。")
    diff.add_argument("--path", help="限制到一个相对路径。")
    diff.add_argument("--json", action="store_true", help="输出 JSON。")

    history = sub.add_parser("history", help="汇总结构整理所需的历史线索。")
    history.add_argument("--project", default=".", help="Git 项目根目录。")
    history.add_argument("--days", type=int, default=90, help="历史窗口天数。")
    history.add_argument("--path", help="限制到一个相对路径。")
    history.add_argument("--max-files-per-commit", type=int, default=30, help="共同变化统计允许的单提交最大文件数。")
    history.add_argument("--json", action="store_true", help="输出 JSON。")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    payload = inspect_diff(args) if args.command == "diff" else inspect_history(args)
    print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else render_markdown(payload))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    raise SystemExit(main())
