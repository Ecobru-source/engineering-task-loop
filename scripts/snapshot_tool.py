#!/usr/bin/env python3
"""对显式文件清单创建快照，并支持带摘要确认的单文件恢复。"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path


MANIFEST = "snapshot.json"


def sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def safe_relative(project: Path, raw: str) -> tuple[str, Path]:
    relative = Path(raw)
    if relative.is_absolute() or ".." in relative.parts:
        raise SystemExit(f"路径必须是项目内相对路径：{raw}")
    target = (project / relative).resolve()
    if not within(target, project):
        raise SystemExit(f"路径越出项目目录：{raw}")
    normalized = target.relative_to(project).as_posix()
    return normalized, target


def default_snapshot_dir(project: Path) -> Path:
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    return Path(tempfile.gettempdir()) / "engineering-task-loop-snapshots" / project.name / stamp


def create_snapshot(args: argparse.Namespace) -> dict[str, object]:
    project = Path(args.project).resolve()
    if not project.is_dir():
        raise SystemExit(f"项目目录不存在：{project}")
    snapshot = Path(args.output).resolve() if args.output else default_snapshot_dir(project)
    if within(snapshot, project):
        raise SystemExit("快照目录必须位于项目目录之外")
    if snapshot.exists() and any(snapshot.iterdir()):
        raise SystemExit(f"快照目录不是空目录：{snapshot}")

    records = []
    seen = set()
    for raw in args.path:
        relative, target = safe_relative(project, raw)
        if relative in seen:
            continue
        seen.add(relative)
        if target.exists() and (target.is_dir() or target.is_symlink()):
            raise SystemExit(f"只支持普通文件或尚不存在的文件：{relative}")
        existed = target.is_file()
        backup_name = hashlib.sha256(relative.encode("utf-8")).hexdigest() + ".bin"
        records.append({
            "path": relative,
            "existed": existed,
            "sha256": sha256(target),
            "backup": backup_name if existed else None,
        })

    snapshot.mkdir(parents=True, exist_ok=True)
    backup_dir = snapshot / "files"
    backup_dir.mkdir(parents=True, exist_ok=True)
    for record in records:
        if record["existed"]:
            shutil.copy2(project / str(record["path"]), backup_dir / str(record["backup"]))

    payload = {
        "schemaVersion": 1,
        "project": str(project),
        "createdAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "files": records,
    }
    (snapshot / MANIFEST).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"快照目录": str(snapshot), "文件数": len(records), "文件": records}


def load_manifest(snapshot: Path) -> dict[str, object]:
    path = snapshot / MANIFEST
    if not path.is_file():
        raise SystemExit(f"缺少快照清单：{path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schemaVersion") != 1 or not isinstance(payload.get("files"), list):
        raise SystemExit("快照清单格式无效")
    return payload


def record_map(payload: dict[str, object]) -> dict[str, dict[str, object]]:
    return {str(item["path"]): item for item in payload["files"] if isinstance(item, dict) and "path" in item}


def bound_project(payload: dict[str, object], requested: str | None) -> Path:
    recorded = Path(str(payload["project"])).resolve()
    project = Path(requested).resolve() if requested is not None else recorded
    if project != recorded:
        raise SystemExit("项目路径与快照记录不一致")
    return project


def inspect_status(args: argparse.Namespace) -> dict[str, object]:
    snapshot = Path(args.snapshot).resolve()
    payload = load_manifest(snapshot)
    project = bound_project(payload, args.project)
    statuses = []
    for relative, record in record_map(payload).items():
        target = project / relative
        current = sha256(target)
        original = record.get("sha256")
        existed = bool(record.get("existed"))
        if existed and current == original:
            state = "未变化"
        elif not existed and current is None:
            state = "仍不存在"
        elif not existed:
            state = "本次后新建"
        elif current is None:
            state = "当前缺失"
        else:
            state = "已变化"
        statuses.append({"路径": relative, "状态": state, "原摘要": original, "当前摘要": current})
    return {"项目": str(project), "快照": str(snapshot), "文件": statuses}


def require_exact(args: argparse.Namespace, project: Path, payload: dict[str, object]) -> tuple[str, Path, dict[str, object]]:
    relative, target = safe_relative(project, args.path)
    if args.confirm_exact_path != relative:
        raise SystemExit("--confirm-exact-path 必须与规范化后的单个目标路径完全一致")
    records = record_map(payload)
    if relative not in records:
        raise SystemExit(f"目标不在快照清单中：{relative}")
    current = sha256(target)
    if args.expected_current_sha != (current or "missing"):
        raise SystemExit("当前文件摘要与 --expected-current-sha 不一致，可能存在并发修改")
    return relative, target, records[relative]


def restore_file(args: argparse.Namespace) -> dict[str, object]:
    snapshot = Path(args.snapshot).resolve()
    payload = load_manifest(snapshot)
    project = bound_project(payload, args.project)
    relative, target, record = require_exact(args, project, payload)
    if not record.get("existed"):
        raise SystemExit("该文件在快照时不存在；如需移除，使用 remove-created-file 并单独确认该路径")
    backup = snapshot / "files" / str(record["backup"])
    if not backup.is_file() or sha256(backup) != record.get("sha256"):
        raise SystemExit("备份文件缺失或摘要不一致")
    if args.dry_run:
        return {"动作": "将恢复单个文件", "路径": relative, "dryRun": True}
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".restore", dir=target.parent)
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        shutil.copy2(backup, temporary)
        os.replace(temporary, target)
    finally:
        if temporary.exists():
            temporary.unlink()
    return {"动作": "已恢复单个文件", "路径": relative, "摘要": sha256(target)}


def remove_created_file(args: argparse.Namespace) -> dict[str, object]:
    snapshot = Path(args.snapshot).resolve()
    payload = load_manifest(snapshot)
    project = bound_project(payload, args.project)
    relative, target, record = require_exact(args, project, payload)
    if record.get("existed"):
        raise SystemExit("该文件在快照时已存在，不能作为本次新建文件移除")
    if not target.exists():
        return {"动作": "文件已经不存在", "路径": relative}
    if target.is_dir() or target.is_symlink():
        raise SystemExit("只允许移除一个明确的普通文件，不处理目录或符号链接")
    if args.dry_run:
        return {"动作": "将移除本次新建的单个文件", "路径": relative, "dryRun": True}
    target.unlink()
    return {"动作": "已移除本次新建的单个文件", "路径": relative}


def add_mutation_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--snapshot", required=True, help="快照目录。")
    parser.add_argument("--project", help="项目目录；省略时使用快照记录，显式提供时必须指向同一项目。")
    parser.add_argument("--path", required=True, help="一个明确的项目内相对文件路径。")
    parser.add_argument("--confirm-exact-path", required=True, help="再次写出规范化后的同一路径。")
    parser.add_argument("--expected-current-sha", required=True, help="当前文件摘要；文件缺失时写 missing。")
    parser.add_argument("--dry-run", action="store_true", help="只报告计划，不写入。")
    parser.add_argument("--json", action="store_true", help="输出 JSON。")


def main() -> int:
    parser = argparse.ArgumentParser(description="显式文件快照与单文件安全恢复。")
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create", help="为明确文件清单创建项目外快照。")
    create.add_argument("--project", default=".", help="项目根目录。")
    create.add_argument("--path", action="append", required=True, help="项目内相对文件路径，可重复。")
    create.add_argument("--output", help="项目外空目录；默认使用系统临时目录。")
    create.add_argument("--json", action="store_true", help="输出 JSON。")

    status = sub.add_parser("status", help="比较当前文件与快照。")
    status.add_argument("--snapshot", required=True, help="快照目录。")
    status.add_argument("--project", help="项目目录；默认使用快照记录。")
    status.add_argument("--json", action="store_true", help="输出 JSON。")

    restore = sub.add_parser("restore-file", help="恢复一个明确文件。")
    add_mutation_args(restore)
    remove = sub.add_parser("remove-created-file", help="移除一个在快照后新建的明确文件。")
    add_mutation_args(remove)

    args = parser.parse_args()
    if args.command == "create":
        result = create_snapshot(args)
    elif args.command == "status":
        result = inspect_status(args)
    elif args.command == "restore-file":
        result = restore_file(args)
    else:
        result = remove_created_file(args)
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    raise SystemExit(main())
