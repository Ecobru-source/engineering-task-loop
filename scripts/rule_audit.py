#!/usr/bin/env python3
"""只读扫描代理规则和项目文档中的确定性候选问题。"""

from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path


LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
STALE_PATTERNS = [
    (re.compile(r"\b(?:currently|for now|this sprint|next sprint|temporary)\b", re.IGNORECASE), "易过期措辞"),
    (re.compile(r"(?:当前版本|本周|本月|这次迭代|暂时|临时方案|后续再说)"), "易过期措辞"),
    (re.compile(r"\b20\d{2}[-/.]\d{1,2}[-/.]\d{1,2}\b"), "具体日期"),
    (re.compile(r"\bTODO\b"), "待办标记"),
]
IGNORE_DIRS = {".git", "node_modules", "Library", "Temp", "Logs", "Builds", "Obj", "dist", "build"}


def discover_targets(project: Path, explicit: str | None) -> list[Path]:
    if explicit:
        target = (project / explicit).resolve()
        try:
            target.relative_to(project)
        except ValueError as exc:
            raise SystemExit("目标必须位于项目目录内") from exc
        if not target.is_file():
            raise SystemExit(f"目标文件不存在：{target}")
        return [target]

    candidates = [project / "AGENTS.md", project / "CLAUDE.md"]
    cursor_rules = project / ".cursor" / "rules"
    if cursor_rules.is_dir():
        candidates.extend(sorted(cursor_rules.glob("*.mdc")))
    return [path for path in candidates if path.is_file()]


def local_link_issue(path: Path, target: str) -> str | None:
    clean = target.strip().split("#", 1)[0]
    if not clean or clean.startswith(("http://", "https://", "mailto:", "#")):
        return None
    clean = clean.strip("<>")
    resolved = (path.parent / clean).resolve()
    if not resolved.exists():
        return f"链接目标不存在：{target}"
    return None


def scan_file(path: Path, project: Path) -> dict[str, object]:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    findings: list[dict[str, object]] = []
    for number, line in enumerate(lines, 1):
        for pattern, label in STALE_PATTERNS:
            if pattern.search(line) and not line.lstrip().startswith("```"):
                findings.append({"类型": label, "行": number, "内容": line.strip()[:240]})
        for target in LINK_RE.findall(line):
            issue = local_link_issue(path, target)
            if issue:
                findings.append({"类型": "断开的本地链接", "行": number, "内容": issue})

    normalized: collections.defaultdict[str, list[int]] = collections.defaultdict(list)
    in_fence = False
    for number, line in enumerate(lines, 1):
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        compact = re.sub(r"\s+", " ", line.strip().lower())
        if not in_fence and len(compact) >= 40:
            normalized[compact].append(number)
    for content, numbers in normalized.items():
        if len(numbers) > 1:
            findings.append({"类型": "文件内重复长行", "行": numbers, "内容": content[:240]})

    return {
        "路径": path.relative_to(project).as_posix(),
        "行数": len(lines),
        "字符数": len(text),
        "候选问题": findings,
    }


def doc_index_candidates(project: Path, threshold: int) -> list[dict[str, object]]:
    results = []
    for root in [project / "docs", project / "Docs", project / "documentation"]:
        if not root.is_dir():
            continue
        for directory in [root, *[p for p in root.rglob("*") if p.is_dir()]]:
            relative_parts = directory.relative_to(project).parts
            if len(relative_parts) > 4 or any(part in IGNORE_DIRS for part in relative_parts):
                continue
            direct_docs = sorted(p for p in directory.glob("*.md") if p.is_file())
            if len(direct_docs) < threshold:
                continue
            has_index = any((directory / name).is_file() for name in ["README.md", "readme.md", "index.md", "INDEX.md"])
            if not has_index:
                results.append({
                    "目录": directory.relative_to(project).as_posix(),
                    "直接文档数": len(direct_docs),
                    "问题": "缺少 README.md 或 index.md",
                })
    return results


def cross_file_duplicates(files: list[Path], project: Path) -> list[dict[str, object]]:
    owners: collections.defaultdict[str, list[str]] = collections.defaultdict(list)
    original: dict[str, str] = {}
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            compact = re.sub(r"\s+", " ", line.strip().lower())
            if len(compact) < 50 or line.strip().startswith(("```", "#")):
                continue
            rel = path.relative_to(project).as_posix()
            if rel not in owners[compact]:
                owners[compact].append(rel)
                original[compact] = line.strip()
    return [
        {"内容": original[key][:240], "文件": paths}
        for key, paths in owners.items()
        if len(paths) > 1
    ]


def inspect(args: argparse.Namespace) -> dict[str, object]:
    project = Path(args.project).resolve()
    if not project.is_dir():
        raise SystemExit(f"项目目录不存在：{project}")
    targets = discover_targets(project, args.target)
    return {
        "项目": str(project),
        "目标文件": [path.relative_to(project).as_posix() for path in targets],
        "文件扫描": [scan_file(path, project) for path in targets],
        "跨文件重复候选": cross_file_duplicates(targets, project),
        "文档索引候选": doc_index_candidates(project, args.doc_threshold),
        "说明": "这些结果是语义体检的候选底稿，不代表应自动删除或改写。",
    }


def render(payload: dict[str, object]) -> str:
    return "# 规则扫描底稿\n\n```json\n" + json.dumps(payload, ensure_ascii=False, indent=2) + "\n```"


def main() -> int:
    parser = argparse.ArgumentParser(description="只读扫描代理规则与文档候选问题。")
    sub = parser.add_subparsers(dest="command", required=True)
    command = sub.add_parser("inspect", help="扫描规则文件。")
    command.add_argument("--project", default=".", help="项目根目录。")
    command.add_argument("--target", help="项目内的单个目标文件。")
    command.add_argument("--doc-threshold", type=int, default=5, help="需要索引的直接 Markdown 文件数量阈值。")
    command.add_argument("--json", action="store_true", help="输出 JSON。")
    args = parser.parse_args()

    payload = inspect(args)
    print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else render(payload))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    raise SystemExit(main())
