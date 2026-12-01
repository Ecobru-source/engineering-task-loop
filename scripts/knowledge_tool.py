#!/usr/bin/env python3
"""项目知识层的状态、初始化、页面写入、搜索和健康检查。"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_ROOT = SKILL_ROOT / "assets" / "templates" / "knowledge"
DEFAULT_DIR = "Docs/AgentKnowledge"
ROOT_FILES = ["SCHEMA.md", "index.md", "log.md", "home.md"]
KNOWLEDGE_DIRS = ["raw/scans", "raw/notes", "raw/assets", "entities", "concepts", "comparisons", "queries", "decisions"]
TYPE_DIR = {
    "entity": "entities",
    "concept": "concepts",
    "comparison": "comparisons",
    "query": "queries",
    "decision": "decisions",
}
MANUAL_BEGIN = "<!-- BEGIN ENGINEERING TASK LOOP MANUAL INDEX -->"
MANUAL_END = "<!-- END ENGINEERING TASK LOOP MANUAL INDEX -->"
HUB_SLUG = "manual-knowledge-hub"
HUB_MARKER = "<!-- MANAGED MANUAL KNOWLEDGE HUB -->"
FOREIGN_INDEX_BEGIN = "<!-- BEGIN GENERATED UNITY AGENT KNOWLEDGE INDEX -->"
FOREIGN_INDEX_END = "<!-- END GENERATED UNITY AGENT KNOWLEDGE INDEX -->"
FOREIGN_MANAGED_PAGES = {
    "home.md",
    "project-map.md",
    "module-index.md",
    "code-roadmap.md",
    "scene-index.md",
    "config-index.md",
}
FRONTMATTER_KEYS = {"title", "created", "updated", "type", "tags", "sources", "confidence"}
WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def today() -> str:
    return dt.date.today().isoformat()


def sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_plan_id(operation: str, payload: dict[str, object]) -> str:
    canonical = json.dumps(
        {"schemaVersion": 1, "operation": operation, "payload": payload},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return "plan-v1-" + sha256_text(canonical)


def require_plan_id(args: argparse.Namespace, expected: str) -> None:
    supplied = getattr(args, "plan_id", None)
    if not supplied:
        raise SystemExit("真实写入必须传入最近一次 dry-run 返回的 --plan-id")
    if not hmac.compare_digest(supplied, expected):
        raise SystemExit("计划 ID 不匹配：目标状态或输入已经变化，请重新执行 dry-run")


def within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def resolve_knowledge(project: Path, relative: str) -> Path:
    raw = Path(relative)
    if raw.is_absolute() or ".." in raw.parts:
        raise SystemExit("知识目录必须是项目内相对路径")
    target = (project / raw).resolve()
    if not within(target, project):
        raise SystemExit("知识目录越出项目目录")
    return target


def is_unity_project(project: Path) -> bool:
    return (
        (project / "Assets").is_dir()
        and (project / "Packages" / "manifest.json").is_file()
        and (project / "ProjectSettings").is_dir()
    )


def split_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    header = text[4:end]
    body = text[end + 5 :]
    result: dict[str, str] = {}
    for line in header.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            result[key.strip()] = value.strip()
    return result, body


def knowledge_pages(knowledge: Path) -> list[Path]:
    pages = []
    for directory in TYPE_DIR.values():
        root = knowledge / directory
        if root.is_dir():
            pages.extend(sorted(root.glob("*.md")))
    return pages


def status_payload(project: Path, knowledge: Path) -> dict[str, object]:
    exists = knowledge.is_dir()
    missing_files = [name for name in ROOT_FILES if not (knowledge / name).is_file()] if exists else ROOT_FILES.copy()
    missing_dirs = [name for name in KNOWLEDGE_DIRS if not (knowledge / name).is_dir()] if exists else KNOWLEDGE_DIRS.copy()
    unity = is_unity_project(project)
    foreign_managed = any((knowledge / name).exists() for name in FOREIGN_MANAGED_PAGES - {"home.md"})
    index_text = (knowledge / "index.md").read_text(encoding="utf-8") if (knowledge / "index.md").is_file() else ""
    return {
        "项目": str(project),
        "知识目录": str(knowledge),
        "存在": exists,
        "完整": exists and not missing_files and not missing_dirs,
        "Unity项目": unity,
        "协作模式": unity and exists,
        "发现外部托管生成页": foreign_managed,
        "发现外部生成索引块": FOREIGN_INDEX_BEGIN in index_text and FOREIGN_INDEX_END in index_text,
        "缺少根文件": missing_files,
        "缺少目录": missing_dirs,
        "人工知识页数": len(knowledge_pages(knowledge)) if exists else 0,
    }


def render_template(name: str) -> str:
    return (TEMPLATE_ROOT / name).read_text(encoding="utf-8").replace("YYYY-MM-DD", today())


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text.rstrip() + "\n")
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def init_knowledge(args: argparse.Namespace) -> tuple[dict[str, object], int]:
    project = Path(args.project).resolve()
    if not project.is_dir():
        raise SystemExit(f"项目目录不存在：{project}")
    knowledge = resolve_knowledge(project, args.knowledge_dir)
    current = status_payload(project, knowledge)
    if current["存在"]:
        if args.plan_id:
            raise SystemExit("知识目录状态已变化，原计划失效，请重新检查")
        return {
            "动作": "未写入",
            "原因": "知识目录已经存在；为避免与既有管理者冲突，不自动补齐或覆盖。",
            "状态": current,
        }, 0

    planned = [str(knowledge / name) for name in ROOT_FILES]
    planned.extend(str(knowledge / name) + "/" for name in KNOWLEDGE_DIRS)
    template_hashes = {name: sha256_text(render_template(name)) for name in ROOT_FILES}
    plan_payload = {
        "project": str(project),
        "knowledge": str(knowledge),
        "planned": planned,
        "unityCompatible": is_unity_project(project),
        "templateHashes": template_hashes,
        "currentState": "missing",
    }
    plan_id = make_plan_id("knowledge-init", plan_payload)
    if args.dry_run:
        return {"动作": "计划初始化", "将创建": planned, "计划ID": plan_id, "dryRun": True, "Unity兼容最小结构": is_unity_project(project)}, 0

    require_plan_id(args, plan_id)

    for directory in KNOWLEDGE_DIRS:
        (knowledge / directory).mkdir(parents=True, exist_ok=True)
    for name in ROOT_FILES:
        atomic_write(knowledge / name, render_template(name))
    with (knowledge / "log.md").open("a", encoding="utf-8") as handle:
        handle.write(f"\n## [{today()}] 初始化 | 创建项目知识层\n- Created: `{knowledge.relative_to(project).as_posix()}/`\n")
    return {"动作": "已初始化", "状态": status_payload(project, knowledge)}, 0


def yaml_list(values: list[str]) -> str:
    return json.dumps(values, ensure_ascii=False)


def source_is_valid(project: Path, source: str) -> bool:
    if source.startswith(("raw:", "http://", "https://")):
        return True
    raw = Path(source)
    if raw.is_absolute() or ".." in raw.parts:
        return False
    return (project / raw).exists()


def source_state(project: Path, sources: list[str]) -> list[dict[str, object]]:
    result = []
    for source in sources:
        if source.startswith(("raw:", "http://", "https://")):
            result.append({"source": source, "sha256": None, "external": True})
        else:
            path = project / source
            result.append({"source": source, "sha256": sha256_file(path), "external": False})
    return result


def page_text(args: argparse.Namespace, created: str, body: str) -> str:
    body = body.strip()
    first_line, separator, remainder = body.partition("\n")
    heading = re.fullmatch(r"#\s+(.+)", first_line)
    if heading and re.sub(r"\s+#+\s*$", "", heading.group(1)).strip() == args.title.strip():
        body = remainder.lstrip("\r\n") if separator else ""
    related = "" if f"[[{HUB_SLUG}]]" in body else f"\n\n## 关联入口\n\n- [[{HUB_SLUG}]]\n"
    return (
        "---\n"
        f"title: {args.title}\n"
        f"created: {created}\n"
        f"updated: {today()}\n"
        f"type: {args.type}\n"
        f"tags: {yaml_list(args.tag or ['project'])}\n"
        f"sources: {yaml_list(args.source or [])}\n"
        f"confidence: {args.confidence}\n"
        "---\n\n"
        f"# {args.title}\n\n"
        f"{body}{related}\n"
    )


def validate_manual_index(text: str) -> None:
    begins, ends = text.count(MANUAL_BEGIN), text.count(MANUAL_END)
    if begins == ends == 0:
        return
    if begins != 1 or ends != 1 or text.index(MANUAL_BEGIN) > text.index(MANUAL_END):
        raise SystemExit("人工索引标记不完整、重复或顺序错误，拒绝写入")


def preflight_manual_write(knowledge: Path, target: Path) -> None:
    hub = knowledge / "concepts" / f"{HUB_SLUG}.md"
    if target == hub:
        raise SystemExit("人工知识入口为托管文件，不能作为普通页面写入")
    if hub.exists() and (not hub.is_file() or HUB_MARKER not in hub.read_text(encoding="utf-8")):
        raise SystemExit(f"人工知识入口路径已被其他内容占用：{hub}")
    validate_manual_index((knowledge / "index.md").read_text(encoding="utf-8"))


def ensure_manual_hub(knowledge: Path) -> dict[str, object]:
    hub = knowledge / "concepts" / f"{HUB_SLUG}.md"
    existed = hub.is_file()
    created = today()
    if existed:
        old_text = hub.read_text(encoding="utf-8")
        if HUB_MARKER not in old_text:
            raise SystemExit(f"人工知识入口路径已被其他内容占用：{hub}")
        created = split_frontmatter(old_text)[0].get("created", today())
    pages = [page for page in knowledge_pages(knowledge) if page != hub]
    links = []
    for page in pages:
        frontmatter, _ = split_frontmatter(page.read_text(encoding="utf-8"))
        links.append(f"- [[{page.stem}]] - {frontmatter.get('title', page.stem)}")
    text = (
        "---\n"
        "title: 人工知识入口\n"
        f"created: {created}\n"
        f"updated: {today()}\n"
        "type: summary\n"
        "tags: [project, navigation]\n"
        "sources: []\n"
        "confidence: medium\n"
        "---\n\n"
        f"{HUB_MARKER}\n\n"
        "# 人工知识入口\n\n"
        "本页只汇总人工维护的项目知识，不替代项目生成路线图或源码。\n\n"
        "## 页面\n\n"
        + ("\n".join(links) if links else "- 暂无人工知识页")
        + "\n"
    )
    atomic_write(hub, text)
    return {"路径": hub.as_posix(), "动作": "更新" if existed else "创建", "链接数": len(links)}


def update_manual_index(knowledge: Path, dry_run: bool) -> dict[str, object]:
    index_path = knowledge / "index.md"
    text = index_path.read_text(encoding="utf-8")
    entries = []
    for page in knowledge_pages(knowledge):
        frontmatter, body = split_frontmatter(page.read_text(encoding="utf-8"))
        title = frontmatter.get("title", page.stem)
        visible_body = re.sub(r"<!--.*?(?:-->|$)", "", body, flags=re.DOTALL)
        summary = next((line.strip() for line in visible_body.splitlines() if line.strip() and not line.lstrip().startswith("#")), "项目知识页")
        entries.append(f"- [[{page.stem}]] - {title}：{summary[:120]}")
    block = MANUAL_BEGIN + "\n" + "\n".join(entries) + "\n" + MANUAL_END
    validate_manual_index(text)
    if MANUAL_BEGIN in text:
        text = re.sub(re.escape(MANUAL_BEGIN) + r".*?" + re.escape(MANUAL_END), block, text, flags=re.DOTALL)
    else:
        text = text.rstrip() + "\n\n" + block + "\n"
    if not dry_run:
        atomic_write(index_path, text)
    return {"索引条目数": len(entries), "dryRun": dry_run}


def put_page(args: argparse.Namespace) -> tuple[dict[str, object], int]:
    project = Path(args.project).resolve()
    knowledge = resolve_knowledge(project, args.knowledge_dir)
    state = status_payload(project, knowledge)
    if not state["完整"]:
        raise SystemExit("知识层不存在或不完整，拒绝写页")
    if not SLUG_RE.fullmatch(args.slug):
        raise SystemExit("slug 只能使用小写字母、数字和单个连字符分隔")
    if args.type not in TYPE_DIR:
        raise SystemExit("不支持的页面类型")
    if args.confidence == "high" and not args.source:
        raise SystemExit("高置信页面至少需要一个来源")
    invalid_sources = [source for source in args.source or [] if not source_is_valid(project, source)]
    if invalid_sources:
        raise SystemExit("以下来源无效或越出项目：" + ", ".join(invalid_sources))
    body_path = Path(args.body_file).resolve()
    if not body_path.is_file():
        raise SystemExit(f"正文文件不存在：{body_path}")
    body = body_path.read_text(encoding="utf-8")
    target = knowledge / TYPE_DIR[args.type] / f"{args.slug}.md"
    preflight_manual_write(knowledge, target)
    existed = target.is_file()
    current_sha = sha256_file(target)
    if existed and not args.expected_sha and not args.dry_run:
        raise SystemExit(f"页面已存在；真实更新必须提供 dry-run 返回的 --expected-sha。当前摘要：{current_sha}")
    if existed and args.expected_sha is not None and args.expected_sha != current_sha:
        raise SystemExit("页面摘要已变化，可能存在并发修改")
    existing_frontmatter = split_frontmatter(target.read_text(encoding="utf-8"))[0] if existed else {}
    created = existing_frontmatter.get("created", today())
    text = page_text(args, created, body)
    hub = knowledge / "concepts" / f"{HUB_SLUG}.md"
    plan_payload = {
        "project": str(project),
        "knowledge": str(knowledge),
        "target": target.relative_to(project).as_posix(),
        "targetSha": current_sha or "missing",
        "bodySha": sha256_file(body_path),
        "newPageSha": sha256_text(text.rstrip() + "\n"),
        "indexSha": sha256_file(knowledge / "index.md"),
        "logSha": sha256_file(knowledge / "log.md"),
        "hubSha": sha256_file(hub) or "missing",
        "schemaSha": sha256_file(knowledge / "SCHEMA.md"),
        "title": args.title,
        "type": args.type,
        "slug": args.slug,
        "sources": source_state(project, args.source or []),
        "tags": args.tag or ["project"],
        "confidence": args.confidence,
    }
    plan_id = make_plan_id("knowledge-put-page", plan_payload)
    result = {
        "动作": "更新页面" if existed else "创建页面",
        "路径": target.relative_to(project).as_posix(),
        "当前摘要": current_sha,
        "expectedSha": current_sha,
        "新摘要": sha256_text(text.rstrip() + "\n"),
        "同时维护": f"concepts/{HUB_SLUG}.md",
        "计划ID": plan_id,
        "dryRun": args.dry_run,
    }
    if args.dry_run:
        return result, 0
    require_plan_id(args, plan_id)
    atomic_write(target, text)
    result["人工知识入口"] = ensure_manual_hub(knowledge)
    index_result = update_manual_index(knowledge, dry_run=False)
    with (knowledge / "log.md").open("a", encoding="utf-8") as handle:
        handle.write(f"\n## [{today()}] 知识更新 | {args.title}\n- {'Updated' if existed else 'Created'}: `{target.relative_to(project).as_posix()}`\n")
    result["索引"] = index_result
    result["写入后摘要"] = sha256_file(target)
    return result, 0


def known_stems(knowledge: Path) -> set[str]:
    stems = {path.stem for path in knowledge_pages(knowledge)}
    stems.update(path.stem for path in knowledge.glob("*.md"))
    return stems


def doctor(args: argparse.Namespace) -> tuple[dict[str, object], int]:
    project = Path(args.project).resolve()
    knowledge = resolve_knowledge(project, args.knowledge_dir)
    state = status_payload(project, knowledge)
    errors: list[str] = []
    warnings: list[str] = []
    if not state["存在"]:
        errors.append("知识目录不存在")
        return {"状态": state, "错误": errors, "警告": warnings}, 1
    errors.extend(f"缺少根文件：{name}" for name in state["缺少根文件"])
    errors.extend(f"缺少目录：{name}" for name in state["缺少目录"])

    stems = known_stems(knowledge)
    index_text = (knowledge / "index.md").read_text(encoding="utf-8") if (knowledge / "index.md").is_file() else ""
    if (MANUAL_BEGIN in index_text) != (MANUAL_END in index_text):
        errors.append("人工索引标记不完整")
    if (FOREIGN_INDEX_BEGIN in index_text) != (FOREIGN_INDEX_END in index_text):
        errors.append("外部生成索引标记不完整")

    for page in knowledge_pages(knowledge):
        text = page.read_text(encoding="utf-8")
        frontmatter, body = split_frontmatter(text)
        missing = sorted(FRONTMATTER_KEYS - set(frontmatter))
        if missing:
            errors.append(f"{page.relative_to(project)} 缺少元数据：{', '.join(missing)}")
        if len(text.splitlines()) > 220:
            warnings.append(f"页面过长：{page.relative_to(project)}")
        for link in WIKILINK_RE.findall(body):
            if Path(link).stem not in stems:
                warnings.append(f"断开的知识链接：{page.relative_to(project)} -> [[{link}]]")
        if page.stem not in index_text:
            warnings.append(f"页面未出现在索引：{page.relative_to(project)}")
        if frontmatter.get("confidence") == "high" and frontmatter.get("sources") in {"", "[]"}:
            errors.append(f"高置信页面没有来源：{page.relative_to(project)}")

    raw_root = knowledge / "raw"
    if raw_root.is_dir():
        for raw_page in raw_root.rglob("*.md"):
            frontmatter, body = split_frontmatter(raw_page.read_text(encoding="utf-8"))
            expected = frontmatter.get("sha256")
            if expected and expected != sha256_text(body.rstrip() + "\n"):
                warnings.append(f"原始材料摘要漂移：{raw_page.relative_to(project)}")

    payload = {"状态": state, "错误": errors, "警告": warnings, "通过": not errors}
    return payload, 0 if not errors else 1


def search(args: argparse.Namespace) -> tuple[dict[str, object], int]:
    project = Path(args.project).resolve()
    knowledge = resolve_knowledge(project, args.knowledge_dir)
    if not knowledge.is_dir():
        raise SystemExit("知识目录不存在")
    terms = [term.lower() for term in re.findall(r"[\w\-\u4e00-\u9fff]+", args.query) if len(term) >= 2]
    results = []
    for page in [*knowledge_pages(knowledge), *[p for p in knowledge.glob("*.md") if p.is_file()]]:
        text = page.read_text(encoding="utf-8")
        lowered = text.lower()
        score = sum(lowered.count(term) for term in terms)
        if score:
            frontmatter, body = split_frontmatter(text)
            snippet = next((line.strip() for line in body.splitlines() if any(term in line.lower() for term in terms)), "")
            results.append({"路径": page.relative_to(project).as_posix(), "标题": frontmatter.get("title", page.stem), "得分": score, "片段": snippet[:240]})
    results.sort(key=lambda item: (-int(item["得分"]), str(item["路径"])))
    return {"查询": args.query, "结果": results[: args.limit]}, 0


def git_changed_files(project: Path) -> set[str]:
    result = subprocess.run(["git", "-C", str(project), "diff", "--name-only", "-z", "HEAD"],
                            encoding="utf-8", capture_output=True, check=False)
    if result.returncode != 0:
        return set()
    changed = {path for path in result.stdout.split("\0") if path}
    status = subprocess.run(["git", "-C", str(project), "ls-files", "--others", "--exclude-standard", "-z"],
                            encoding="utf-8", capture_output=True, check=False)
    if status.returncode == 0:
        changed.update(path for path in status.stdout.split("\0") if path)
    return changed


def affected(args: argparse.Namespace) -> tuple[dict[str, object], int]:
    project = Path(args.project).resolve()
    knowledge = resolve_knowledge(project, args.knowledge_dir)
    changed = git_changed_files(project)
    results = []
    for page in knowledge_pages(knowledge):
        frontmatter, _ = split_frontmatter(page.read_text(encoding="utf-8"))
        source_text = frontmatter.get("sources", "")
        matched = sorted(path for path in changed if path in source_text)
        if matched:
            results.append({"页面": page.relative_to(project).as_posix(), "变化来源": matched})
    return {"变化文件": sorted(changed), "可能受影响页面": results, "说明": "结果只按显式来源匹配，语义影响仍需人工判断。"}, 0


def add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project", default=".", help="项目根目录。")
    parser.add_argument("--knowledge-dir", default=DEFAULT_DIR, help="项目内知识目录。")
    parser.add_argument("--json", action="store_true", help="输出 JSON。")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="维护项目知识层。")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text in [
        ("status", "查看知识层状态。"),
        ("doctor", "检查知识层健康。"),
        ("affected", "列出可能受当前改动影响的页面。"),
    ]:
        command = sub.add_parser(name, help=help_text)
        add_common(command)

    init = sub.add_parser("init", help="创建兼容的最小知识层。")
    add_common(init)
    init.add_argument("--dry-run", action="store_true", help="只报告将创建的内容。")
    init.add_argument("--plan-id", help="真实写入时回传最近一次 dry-run 的计划 ID。")

    put = sub.add_parser("put-page", help="创建或更新一个人工知识页。")
    add_common(put)
    put.add_argument("--type", required=True, choices=sorted(TYPE_DIR), help="页面类型。")
    put.add_argument("--title", required=True, help="页面标题。")
    put.add_argument("--slug", required=True, help="小写连字符文件名，不含扩展名。")
    put.add_argument("--source", action="append", help="项目内来源路径，可重复。")
    put.add_argument("--tag", action="append", help="标签，可重复。")
    put.add_argument("--confidence", choices=["low", "medium", "high"], default="medium", help="置信度。")
    put.add_argument("--body-file", required=True, help="只含正文的 UTF-8 Markdown 文件。")
    put.add_argument("--expected-sha", help="更新已有页面时要求的当前摘要。")
    put.add_argument("--dry-run", action="store_true", help="只报告计划。")
    put.add_argument("--plan-id", help="真实写入时回传最近一次 dry-run 的计划 ID。")

    search_parser = sub.add_parser("search", help="搜索知识层。")
    add_common(search_parser)
    search_parser.add_argument("--query", required=True, help="查询文本。")
    search_parser.add_argument("--limit", type=int, default=10, help="最大结果数。")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    project = Path(args.project).resolve()
    knowledge = resolve_knowledge(project, args.knowledge_dir)
    if args.command == "status":
        payload, code = status_payload(project, knowledge), 0
    elif args.command == "init":
        payload, code = init_knowledge(args)
    elif args.command == "put-page":
        payload, code = put_page(args)
    elif args.command == "doctor":
        payload, code = doctor(args)
    elif args.command == "search":
        payload, code = search(args)
    else:
        payload, code = affected(args)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    raise SystemExit(main())
