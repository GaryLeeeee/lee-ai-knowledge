# lee-ai-knowledge

个人项目的协作规则与技能。仅接入用户明确授权的仓库，不安装到全局目录或公司项目。单机可用，跨设备同步时建议使用私有 Git 仓库。

| 入口 | 用途 |
| --- | --- |
| [AGENTS.md](AGENTS.md) | 个人偏好、版本收尾和 Git 授权约定 |
| [`$git-workflow`](skills/git-workflow/SKILL.md) | 拟定提交描述、核对范围、处理 Git 操作 |
| [`$privacy-check`](skills/privacy-check/SKILL.md) | 在已接入项目的根目录检查待提交内容与提交身份 |
| [`$code-review`](skills/code-review/SKILL.md) | 按变更审查缺陷、兼容性与验证缺口 |

## 授权一个项目

1. 用户明确指定后，在本库已忽略的 `projects.local.json` 登记准确路径。使用独立 Git 仓库的真实根目录，键名与目录名相同。新机器需重新登记。

   ```json
   {"my-game": "~/projects/my-game"}
   ```

2. 在目标仓库根目录的 `AGENTS.md` 声明「仅在用户已授权本项目且本机存在 `agent/AGENTS.md` 时，读取其中的个人补充约定」。项目原有规则保留。
3. 在本库执行[接入脚本](scripts/sync.py)，将 `my-game` 换成已登记的项目名。需要 Python 3.9+ 和 Git。

   ```sh
   python3 scripts/sync.py --project my-game --apply
   python3 scripts/sync.py --project my-game --check
   ```

## 接入范围

- `agent/AGENTS.md` 和 `agent/skills/` 链接到本库。项目 `.agents/skills/` 通过相对链接发现这 3 个技能，项目专属技能保持独立。本库已有内容变更后无需重新复制。
- 链接由目标仓库的 `.git/info/exclude` 在本机忽略。同名文件、已有独立 `agent/` 目录或覆盖规则冲突时停止。脚本不会遍历其他仓库。
- `--check` 只读，返回 0 表示已接入，1 表示未完整接入，2 表示未获准或有冲突。停用时**先**执行 `python3 scripts/sync.py --project my-game --remove`，再从本机名单删除该项。仅删名单不会自动解除链接。
- 修改工具后运行 `python3 -m unittest discover -s tests`。测试在临时主目录和独立 Git 仓库内执行。

[Codex 指令文件](https://learn.chatgpt.com/docs/agent-configuration/agents-md) · [技能发现与调用](https://learn.chatgpt.com/docs/build-skills)
