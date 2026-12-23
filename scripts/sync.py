"""Manage private links only in one named, registered Git checkout."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile

from projects import BRIDGES, LINKS, RULES, SOURCES, project

MARKER = b"# lee-ai-knowledge:begin"
END = b"# lee-ai-knowledge:end"
BLOCK = b"\n" + MARKER + b"\n/agent/\n" + b"".join(b"/" + p.encode() + b"\n" for p in BRIDGES) + END + b"\n"


def replace(path, old, updated):
    path.parent.mkdir(exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(updated)
    try:
        if path.is_symlink() or (path.read_bytes() if path.exists() else b"") != old:
            raise ValueError("排除文件已被其他进程修改，未覆盖。")
        if path.exists():
            os.chmod(tmp.name, path.stat().st_mode & 0o777)
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def sync(name, mode):
    root = project(name)
    git = ["git", "-C", str(root)]
    if mode != "remove":
        guide = root / "AGENTS.md"
        if os.path.lexists(root / "AGENTS.override.md"):
            raise ValueError("项目已有覆盖规则，已保留原配置。")
        if guide.is_symlink() or not guide.is_file() or RULES not in guide.read_text(encoding="utf-8"):
            raise ValueError("请先在项目 AGENTS.md 中声明可选的本机规则 " + RULES + "。")
    if subprocess.check_output(git + ["ls-files", "-z", "--", "agent", *BRIDGES], stderr=subprocess.DEVNULL):
        raise ValueError("个人链接位置已有 Git 跟踪内容，未改动。")
    exclude = root / ".git/info/exclude"
    old = exclude.read_bytes() if exclude.exists() else b""
    installed = BLOCK in old
    if old.count(MARKER) != int(installed) or old.count(END) != int(installed):
        raise ValueError("Git 本机排除区有手工改动，请先核对。")
    if not installed and (root / "agent").exists():
        raise ValueError("已有其他 agent 目录，未接管。")
    present, missing = [], []
    for rel, source in LINKS.items():
        link = root / rel
        if mode != "remove" and rel in SOURCES:
            entry = source if rel == RULES else source / "SKILL.md"
            if source.is_symlink() or entry.is_symlink() or not entry.is_file():
                raise ValueError("缺少规则或技能文件。")
        if link.is_symlink() and os.readlink(link) == str(source):
            present.append((link, source))
        elif os.path.lexists(link):
            raise ValueError("已有同名文件或技能，未覆盖 " + rel)
        else:
            missing.append((link, source))

    if mode == "remove":
        if not installed and present:
            raise ValueError("未找到本工具的排除标记，保留现有链接。")
        # Do not expose a user's additional private files to Git on removal.
        owned = {root / rel for rel in SOURCES} | {root / "agent/skills"}
        for folder in (root / "agent", root / "agent/skills"):
            if folder.is_dir() and any(entry not in owned for entry in folder.iterdir()):
                raise ValueError("agent 目录还有其他本机文件，请先移至安全位置再解除接入。")
        for link, source in reversed(present):
            if link.is_symlink() and os.readlink(link) == str(source):
                link.unlink()
        for folder in (root / "agent/skills", root / "agent"):
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
        if installed:
            replace(exclude, old, old.replace(BLOCK, b"", 1))
        print("已停用该项目的个人规则与技能，其他设置保持不变。")
        return 0

    def excluded():
        check = subprocess.run(git + ["check-ignore", "--", *LINKS], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL)
        return check.returncode == 0 and set(check.stdout.splitlines()) == {p.encode() for p in LINKS}

    if installed and not missing and excluded():
        print("该项目的本机规则和 3 个技能已接入，链接均已被 Git 忽略。")
        return 0
    if mode == "check":
        print("当前项目还未完整接入。")
        return 1
    created, folders = [], []
    if not installed:
        replace(exclude, old, old + BLOCK)
    try:
        for link, source in missing:
            for parent in (link.parent.parent, link.parent):
                if not parent.exists():
                    parent.mkdir()
                    folders.append(parent)
            link.symlink_to(source, target_is_directory=link != root / RULES)
            created.append((link, source))
        if not excluded():
            raise ValueError("个人链接未被 Git 忽略，已回滚本次安装。")
    except Exception:
        for link, source in created:
            if link.is_symlink() and os.readlink(link) == str(source):
                link.unlink()
        for folder in reversed(folders):
            if not any(folder.iterdir()):
                folder.rmdir()
        if not installed:
            replace(exclude, old + BLOCK, old)
        raise
    print("已接入指定项目，未修改全局配置。")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="本机名单中的个人项目名")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", dest="mode", action="store_const", const="check", help="只读检查（默认）")
    mode.add_argument("--apply", dest="mode", action="store_const", const="apply", help="接入该项目")
    mode.add_argument("--remove", dest="mode", action="store_const", const="remove", help="解除该项目的链接")
    args = parser.parse_args()
    try:
        sys.exit(sync(args.project, args.mode or "check"))
    except ValueError as exc:
        print("未完成。", exc, file=sys.stderr)
        sys.exit(2)
    except (OSError, RuntimeError, subprocess.CalledProcessError):
        print("未完成。请核对仓库路径、Git 忽略规则和权限。", file=sys.stderr)
        sys.exit(2)
