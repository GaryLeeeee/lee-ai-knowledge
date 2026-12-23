"""Resolve one explicitly selected local checkout. Never search other projects."""
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ("git-workflow", "privacy-check", "code-review")
RULES = "agent/AGENTS.md"
SOURCES = {RULES: ROOT / "AGENTS.md", **{
    "agent/skills/" + name: ROOT / "skills" / name for name in SKILLS
}}
# Codex discovers project skills at .agents/skills. All three links go
# through the checkout's private agent/ directory, never a global directory.
BRIDGES = {".agents/skills/" + name: Path("../../agent/skills") / name for name in SKILLS}
LINKS = {**SOURCES, **BRIDGES}


def project(name):
    registry = ROOT / "projects.local.json"
    if registry.is_symlink() or not registry.is_file():
        raise ValueError("请先在本机 projects.local.json 登记获准的个人项目。")
    try:
        entries = json.loads(registry.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        raise ValueError("本机项目名单不可读或格式错误。") from None
    raw = entries.get(name) if isinstance(entries, dict) else None
    if not isinstance(raw, str) or not raw.startswith(("/", "~/")):
        raise ValueError("项目未登记或路径无效。")
    path = Path(raw).expanduser()
    protected = {ROOT, Path.home().resolve(), Path.home().resolve() / ".agents",
                 Path.home().resolve() / ".codex", Path("/")}
    if os.environ.get("CODEX_HOME"):
        protected.add(Path(os.environ["CODEX_HOME"]).expanduser().resolve())
    if path.name != name or path.resolve() != path or path in protected:
        raise ValueError("项目名和真实根目录不匹配，或目标是受保护的目录。")
    if not (path / ".git").is_dir() or (path / ".git").is_symlink():
        raise ValueError("请选择拥有独立 .git 目录的仓库根目录。")
    for rel in ("agent", "agent/skills", ".agents", ".agents/skills", ".git/info", ".git/info/exclude"):
        if (path / rel).is_symlink():
            raise ValueError("目标目录或 Git 排除文件是软链接，已停止。")
    if any(os.environ.get(k) for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")):
        raise ValueError("请清除临时 Git 路径覆盖后重试。")
    actual = subprocess.check_output(["git", "-C", path, "rev-parse", "--show-toplevel"],
                                     stderr=subprocess.DEVNULL)
    if Path(os.fsdecode(actual.rstrip(b"\n"))) != path:
        raise ValueError("目标不是该仓库的工作区根目录。")
    return path
