"""Read-only Git privacy triage. Never print matching text or Git identities."""
import argparse
from pathlib import Path
import os
import re
import subprocess
import sys

EXCLUDE = ":(exclude,glob,icase)**/config.toml"
LIMIT = 2 * 1024 * 1024
ANON = re.compile(r"@users\.noreply\.(github|gitlab)\.com$", re.I)
SENSITIVE_NAME = re.compile(
    r"^(?:\.env(?:\..*)?|\.npmrc|\.netrc|id_(?:rsa|ed25519)|(?:secrets?|credentials)\.json|"
    r".+\.local\.json|.+\.(?:pem|p12|pfx|key|keystore|mobileprovision))$", re.I)
RULES = {
    "个人路径": r"(?:/(?:Users|home|var/folders)/[^/\s]+/|[a-z]:[\\/]Users[\\/][^\\/\s]+[\\/])",
    "邮箱": r"[\w.%+-]+@[\w.-]+\.[a-z]{2,}",
    "手机或证件号码": r"(?<!\d)(?:1[3-9]\d{9}|\d{17}[\dX])(?!\d)",
    "应用或云环境标识": r"\b(?:wx[a-z0-9]{16}|(?:prod|cloud|env)-[a-z0-9]{10,})\b",
    "私钥或令牌": r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:gh[porsu]_\w{24,}|github_pat_\w{30,}|"
                  r"sk-[\w-]{20,}|AKIA[A-Z0-9]{16}|AKID\w{16,}|xox[baprs]-[\w-]{10,}|"
                  r"eyJ[\w-]{10,}\.[\w-]{8,}\.[\w-]{8,}|Bearer\s+[\w./-]{12,})",
    "连接串": r"(?:mysql|rediss?|mongodb(?:\+srv)?|postgres(?:ql)?)://|://[^\s/:]+:[^\s@/]+@",
    "疑似凭据赋值": r"""(?<![a-z0-9])(?:api[_-]?key|app[_-]?secret|secret(?:key|id)?|token|password|passwd|pwd|"""
                  r"""access[_-]?key|authorization|private[_-]?key)["']?\s*[:=]\s*"""
                  r"""(?:["'][^"'\r\n]{4,}["']|[\w+./=-]{8,}(?=\s*$))""",
}
PATTERNS = [(label, re.compile(regex, re.I)) for label, regex in RULES.items()]
DIFF = ["diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--no-color", "--diff-filter=ACMRTU"]


def git(*args):
    return subprocess.run(["git", "--no-pager", *args], check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL).stdout


def paths(*args):
    data = git(*args, "-z", "--", ".", EXCLUDE)
    return [os.fsdecode(p) for p in data.split(b"\0") if p and os.fsdecode(p).split("/")[-1].casefold() != "config.toml"]


def location(name):
    if not name.isprintable() or any(pattern.search(name) for _, pattern in PATTERNS):
        return "（路径已隐藏）"
    return name


def added(patch):
    number = None
    for line in patch.split("\n"):
        hunk = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)", line)
        if hunk:
            number = int(hunk[1])
        elif number is not None and line.startswith(("+", " ")):
            if line.startswith("+"):
                yield number, line[1:]
            number += 1


def inspect(name, mode):
    path = Path(name)
    if SENSITIVE_NAME.fullmatch(path.name) and path.name not in {".env.example", ".env.sample", ".env.template"}:
        return ["本地配置或凭据文件，未读内容"]
    pathspec = ":(literal)" + name
    if mode == "暂存":
        if not git("ls-files", "--stage", "--", pathspec).startswith(b"100"):
            return ["特殊文件，需复核"]
        size = int(git("cat-file", "-s", ":" + name))
    else:
        if path.is_symlink() or not path.is_file() or path.resolve() != Path.cwd() / path:
            return ["链接或特殊文件，需复核"]
        size = path.stat().st_size
    if size > LIMIT:
        return ["超过 2 MiB，需复核"]
    if mode == "新增":
        data = path.read_bytes()
    else:
        flag = ["--cached"] if mode == "暂存" else []
        data = git(*DIFF, *flag, "--unified=0", "--", pathspec)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return ["非 UTF-8 文本或二进制，需复核"]
    if "\0" in text or (mode != "新增" and "\nBinary files " in text):
        return ["二进制，需复核"]
    lines = enumerate(text.splitlines(), 1) if mode == "新增" else added(text)
    hits = {}
    for number, line in lines:
        for label, pattern in PATTERNS:
            if pattern.search(line):
                hits.setdefault(label, number)
    return [f"第 {n} 行 {kind}" for kind, n in hits.items()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged", action="store_true", help="仅检查暂存区")
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
    from projects import LINKS, SOURCES, project
    root = Path.cwd()
    role = ".agents/skills/privacy-check"
    link = root / role
    if (project(root.name) != root or not link.is_symlink() or os.readlink(link) != str(LINKS[role])
            or link.resolve() != SOURCES["agent/skills/privacy-check"]):
        raise ValueError("未授权或未接入的仓库")
    groups = {"暂存": paths(*DIFF, "--cached", "--name-only")}
    if not args.staged:
        groups["未暂存"] = paths(*DIFF, "--name-only")
        groups["新增"] = paths("ls-files", "--others", "--exclude-standard")
    ignored = set(paths("ls-files", "--cached", "--ignored", "--exclude-standard"))
    attention = False
    for mode, files in groups.items():
        print(f"{mode} {len(files)} 个文件")
        for name in files:
            findings = inspect(name, mode)
            if name in ignored:
                findings.append("已跟踪但命中忽略规则")
            if findings:
                print(f"  {location(name)}  " + "，".join(findings))
                attention = True
    for role, label in [("AUTHOR", "作者"), ("COMMITTER", "提交者")]:
        try:
            ident = git("var", f"GIT_{role}_IDENT").decode("utf-8", "replace")
            match = re.search(r"<([^>]+)>", ident)
        except subprocess.CalledProcessError:
            match = None
        anonymous = bool(match and ANON.search(match[1]))
        print(label + ("使用 noreply 邮箱" if anonymous else "邮箱需复核"))
        attention |= not anonymous
    print("已跳过 config.toml。未检查历史、忽略的本地文件和非文本内容。")
    return int(attention)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError):
        print("检查未完成。请在已登记且接入的个人项目根目录运行，并核对读取权限。", file=sys.stderr)
        sys.exit(2)
