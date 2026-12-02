# Claude Code 运行与安装

本 skill 使用 Agent Skills 通用目录结构：一个 `SKILL.md` 主入口，以及同目录的 `references/`、`scripts/`、`templates/`、`examples/`。Codex 与 Claude Code 共用这些内容；本文件只说明 Claude Code 的发现路径、调用方式和运行时差异。

官方说明：[Claude Code Skills](https://code.claude.com/docs/en/skills)。

## 1. 安装

### 个人安装（所有项目可用）

将整个仓库目录复制或克隆到个人技能目录，确保 `SKILL.md` 与 references/scripts 等目录保持相对位置：

**macOS / Linux**

```bash
mkdir -p ~/.claude/skills
git clone https://github.com/QAFlowStudio/testcase-design-assistant.git \
  ~/.claude/skills/testcase-design-assistant
```

**Windows PowerShell**

```powershell
New-Item -ItemType Directory -Force "$HOME/.claude/skills" | Out-Null
git clone https://github.com/QAFlowStudio/testcase-design-assistant.git `
  "$HOME/.claude/skills/testcase-design-assistant"
```

如果目录已存在，先检查本地修改并备份；不要直接覆盖用户数据。

### 项目安装（仅当前仓库共享）

将整个 skill 目录放在项目的 `.claude/skills/testcase-design-assistant/` 下，确保入口为：

```text
.claude/skills/testcase-design-assistant/SKILL.md
```

项目级技能随仓库提交，团队成员在该项目中启动 Claude Code 后可发现。安装前应审阅技能内容，并遵循项目的 workspace trust 与权限设置。

## 2. 发现与调用

- Claude Code 可根据 frontmatter 的 `description` 自动判断是否启用 skill。
- 可在 Claude Code 输入 `/testcase-design-assistant` 显式调用；若存在同名技能，先用 `/skills` 检查实际加载来源。
- 若刚安装或修改技能后未发现，重启会话并检查技能目录、文件名大小写和 YAML frontmatter。
- 不需要将本仓库内容复制到 `CLAUDE.md`；技能通过 `SKILL.md` 按需加载，详细规则由主文件中的相对链接按需读取。

## 3. 运行时要求与能力边界

- Python 3.10+；生成器和自测脚本只使用 Python 标准库。具体命令以当前操作系统可用的 `python`、`python3` 或 Windows `py -3` 为准。
- 在 Claude Code 中，从**任务工作目录**执行脚本；`$SKILL_ROOT`（或 PowerShell 的 `$skillRoot`）指向安装目录。输入、`work/` 和 `outputs/` 均放在 skill 安装目录之外。
- Claude Code 的文件、终端和外部工具访问受当前会话权限、项目信任和组织策略控制。Skill 指令不会自动授予权限，也不会绕过工具确认。
- 本 skill 不假定 Claude Code 会话拥有 Codex 的特定工具、MCP 连接器或在线表格能力。缺少能力时先完成可独立完成的本地设计与导出，并如实报告未执行的外部动作。
- 不要把 Claude Code 的 subagent 当成默认要求。默认单代理；只有任务复杂且模块可独立时，才按主 skill 的分工约束委派。

## 4. 命令示例

在任务目录中执行。以下仅展示调用方式；请将路径替换为真实安装目录。

**macOS / Linux**

```bash
skill_root="$HOME/.claude/skills/testcase-design-assistant"
mkdir -p work outputs
cp "$skill_root/examples/minimal.json" work/cases.json
python3 -X utf8 -B "$skill_root/scripts/build_testcase_workbook.py" \
  --input work/cases.json --output outputs/示例.xlsx
python3 -X utf8 -B "$skill_root/scripts/selftest.py"
python3 -X utf8 -B "$skill_root/scripts/selftest_contract.py"
python3 -X utf8 -B "$skill_root/scripts/selftest_io.py"
python3 -X utf8 -B "$skill_root/scripts/selftest_progress.py"
python3 -X utf8 -B "$skill_root/scripts/validate_skill.py"
```

**Windows PowerShell**

```powershell
$skillRoot = Join-Path $HOME '.claude/skills/testcase-design-assistant'
New-Item -ItemType Directory -Force work, outputs | Out-Null
Copy-Item (Join-Path $skillRoot 'examples/minimal.json') 'work/cases.json'
python -X utf8 -B (Join-Path $skillRoot 'scripts/build_testcase_workbook.py') `
  --input 'work/cases.json' --output 'outputs/示例.xlsx'
python -X utf8 -B (Join-Path $skillRoot 'scripts/selftest.py')
python -X utf8 -B (Join-Path $skillRoot 'scripts/selftest_contract.py')
python -X utf8 -B (Join-Path $skillRoot 'scripts/selftest_io.py')
python -X utf8 -B (Join-Path $skillRoot 'scripts/selftest_progress.py')
python -X utf8 -B (Join-Path $skillRoot 'scripts/validate_skill.py')
```

检查每条命令的退出码和 JSON 摘要。不得把示例文件当作真实需求；不得在未核实输出的情况下报告导出成功。

## 5. 与 Codex 的差异

| 项目 | Codex | Claude Code |
|---|---|---|
| 发现入口 | Skill 目录与 `SKILL.md`，可用 `$testcase-design-assistant` | `~/.claude/skills/` 或项目 `.claude/skills/`，可用 `/testcase-design-assistant` |
| 主流程 | 本仓库的 `SKILL.md` | 同一份 `SKILL.md` |
| 展示元数据 | `agents/openai.yaml` | Claude Code 使用 skill frontmatter 与目录名 |
| 文件/命令执行 | 取决于 Codex 当前工具和权限 | 取决于 Claude Code 当前工具、权限和项目策略 |
| 子代理 | 非默认，按任务需要 | 非默认，按任务需要 |
| 业务规则和数据契约 | 共用 | 共用 |

本仓库没有在此声称已完成所有 Claude Code 版本的端到端验证。CI 验证 Python 工具与文件契约；Claude Code 的安装发现、显式调用和权限行为仍需在目标版本中按本文件人工验收。
