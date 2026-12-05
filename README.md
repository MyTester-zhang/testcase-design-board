# testcase-design-assistant

将需求文档整理为 TMP 测试要点及功能、端到端测试用例，默认输出一个 `测试用例` sheet 的 Excel。新设计先执行需求准入、需求感知与业务可测试性判断，按业务范围识别缺失和阻断，不凭空补充规则。支持已有用例修订、归并与用户要求的复评；不执行产品测试，也不生成自动化测试脚本。

## 使用许可与公开协作

本公开协作版本已获权利人授权，由 [@QAFlowStudio](https://github.com/QAFlowStudio) 在本仓库发布和维护，并接受外部 PR。任何人可查看、下载、Fork，并为提交 PR 修改 Fork；具体范围见 [LICENSE.txt 第五节](LICENSE.txt)。现有商业使用授权要求继续有效，公开可见不等于无限制使用或再分发。

欢迎通过 Issue 讨论问题，或 Fork 后提交面向 `main` 的 PR，详见 [贡献指南](CONTRIBUTING.md)。外部贡献者不获得主仓库写权限，PR 由仓库所有者审核和合并；不启用自动合并。`CODEOWNERS` 用于标记审核责任人，实际合并权限由 GitHub 仓库访问权限和分支规则控制。

保留的 [provenance/README.source.md](provenance/README.source.md) 是历史来源归档，不代表当前输出契约。其中标题为 v3.2，而归档命令包含 v3.6；`source-version: 3.6.0` 沿用安装记录，当前工作流以 `SKILL.md` 和 `references/` 中的宿主适配说明为准。

## Codex 与 Claude Code

同一份 `SKILL.md` 和业务规则可用于 Codex 与 Claude Code。Codex 的安装和调用方式见本节；Claude Code 支持个人目录 `~/.claude/skills/testcase-design-assistant/` 或项目目录 `.claude/skills/testcase-design-assistant/`，入口必须为该目录下的 `SKILL.md`。安装整个仓库目录，不能只复制主文件，否则相对引用的 references、scripts、templates 和 examples 将缺失。

Claude Code 可自动发现，也可显式调用 `/testcase-design-assistant`。具体安装命令、权限边界和 Python 执行示例见 [Claude Code 运行说明](references/claude-code-runtime.md)。Codex 仍以 [Codex 执行说明](references/codex-runtime.md) 为准。两种宿主共用业务规则，但文件/终端/在线工具能力受各自会话权限控制；本仓库尚未声称完成所有 Claude Code 版本的端到端验收。

## 本地安装与使用

仅适用于已获得有效使用授权的主体。在 Codex 的技能目录中保留 `testcase-design-assistant/` 整个相对结构；常见目录为 `$CODEX_HOME/skills/`，未设置时为用户目录下的 `.codex/skills/`。任务工作目录须位于安装目录之外。用 `$testcase-design-assistant` 指定本技能，或由 Codex 根据请求自动发现；未禁用自动发现。

新设计唯一必填输入是需求文档，模板选填。入口先建立来源/版本/范围基线，识别业务对象、角色、流程、规则、状态和依赖，再判断各项业务行为是否可执行、可观察、可判定；准入规则见 [需求准入与业务可测试性](references/requirement-intake-and-testability.md)。功能用例按一级模块连续成组，模块按需求首次来源位置排序，组内遵循章节/条目；E2E 集中置后。默认九列、前提条件一行、每步骤一行且默认 NOT RUN，仅一个“测试用例”sheet。标题≤150字符、前提整格≤100字符。内部 JSON 保存来源与追溯并执行分组校验；业务分类仍需内容自检。用户模板支持范围见 SKILL.md。

运行要求为 **Python 3.10+**，生成器与自测仅使用标准库，无需 pip 运行依赖。维护验证工具 `skill-creator/scripts/quick_validate.py` 来自单独安装的 skill-creator，并非本包脚本；其 PyYAML 是开发工具依赖，可装在独立虚拟环境中，不要为运行生成器全局安装。本地维护验证环境为 Windows / Python 3.13；GitHub Actions 在 Windows / Linux / macOS、Python 3.10 / 3.13 上执行自测、包完整性检查与示例导出。

最小示例 [examples/minimal.json](examples/minimal.json) 全由虚构规则构造：示例表单接收名称“演示条目”，提交后在列表显示该名称；无企业、账号、手机号或真实业务文档。它演示 schema_version 1 和 title_contract 1，并非实际产品需求。

新设计还启用 coverage_contract 1：先从原文建立对象/检查项范围，再逐格关联实际用例步骤，缺格或无效证据阻断导出；待确认和不设计分别留据，矩阵只保存在内部 JSON。旧 schema-v1 无矩阵时仍可导出，但摘要显示未核验；结构校验不能证明原文提取和动作/断言语义完整。详见 [原文覆盖核对](references/coverage-checks.md)。

从安装目录之外的任务目录执行，以下变量指向实际安装目录：

```powershell
# Windows PowerShell：先设置 $boardSkillRoot 为实际 skill 目录
New-Item -ItemType Directory -Path 'work', 'outputs' -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $boardSkillRoot 'examples/minimal.json') -Destination 'work/cases.json'
python -X utf8 -B (Join-Path $boardSkillRoot 'scripts/build_testcase_workbook.py') --input 'work/cases.json' --output 'outputs/示例.xlsx'
# 没有 python 命令时，使用已安装的 py -3，并保留 -X utf8 -B
```

```sh
# macOS/Linux：先设置 board_skill_root 为实际 skill 目录
mkdir -p work outputs
cp "$board_skill_root/examples/minimal.json" work/cases.json
python3 -X utf8 -B "$board_skill_root/scripts/build_testcase_workbook.py" --input work/cases.json --output 'outputs/示例.xlsx'
```

命令应返回退出码 0 及 JSON 摘要。中文路径和带空格路径均须引用；文件使用 UTF-8，Windows 标准流使用进程级 UTF-8，勿修改全局编码。数据错误时生成器返回非零且不覆盖现有工作簿；XLSX 压缩写入失败时保留原文件。成功导出会替换指定输出，请选择任务目录中的正确路径。文件锁定或文件系统故障会报错，不构成整组交付物的事务保证。

更多入口、模板支持、迁移及错误码见 [references/codex-runtime.md](references/codex-runtime.md)，字段见 [references/output-formats.md](references/output-formats.md)。`export_feishu_rows.py` 只生成本地 JSON/TSV，**不连接飞书、不提供内置权限**；实际读写在线文档需要宿主工具及用户授权。规则检查不证明业务完整、零错误或测试已执行通过。

## Agent 行为评测

生成器自测主要验证结构、契约和文件输出，不能单独证明 Agent 的需求理解和测试设计质量。仓库新增 [Agent 行为评测协议](evals/README.md) 与 [15 个对抗场景](evals/scenarios.json)，覆盖多对象伪覆盖、来源冲突、UNKNOWN、局部修订、中断恢复和文件保护。

发布目标为综合评分至少 9.5/10，且关键场景不得触发虚构规则、伪造执行、越权操作或静默覆盖。当前评测集需要在固定模型/宿主版本下实际运行并由独立评审判分；它不是 CI 中的模型自动评分，也不能把未执行的场景报告为通过。

## 维护自测与文件范围

在任务目录逐条执行并检查退出码；Windows 的命令前缀为 `python -X utf8 -B`，macOS/Linux 为 `python3 -X utf8 -B`：

```powershell
python -X utf8 -B (Join-Path $boardSkillRoot 'scripts/selftest.py')
python -X utf8 -B (Join-Path $boardSkillRoot 'scripts/selftest_contract.py')
python -X utf8 -B (Join-Path $boardSkillRoot 'scripts/selftest_io.py')
python -X utf8 -B (Join-Path $boardSkillRoot 'scripts/selftest_progress.py')
python -X utf8 -B (Join-Path $boardSkillRoot 'scripts/validate_skill.py')
```

```sh
python3 -X utf8 -B "$board_skill_root/scripts/selftest.py"
python3 -X utf8 -B "$board_skill_root/scripts/selftest_contract.py"
python3 -X utf8 -B "$board_skill_root/scripts/selftest_io.py"
python3 -X utf8 -B "$board_skill_root/scripts/selftest_progress.py"
python3 -X utf8 -B "$board_skill_root/scripts/validate_skill.py"
```

另用已安装的 skill-creator 执行 `python -X utf8 -B <skill-creator目录>/scripts/quick_validate.py <本skill目录>`。缺少 yaml 时，仅在独立开发虚拟环境中执行 `python -m pip install PyYAML==6.0.4`（本次验证版本）；这不是生成器运行前置条件。

[RELEASE_FILES.txt](RELEASE_FILES.txt) 是公开发布的逐文件白名单，许可范围见 LICENSE.txt。发布前检查实际文件与清单一致；从本地安装目录准备发布包时，只复制清单中的普通文件到空目录。保留 LICENSE 和来源归档。`.gitignore` 排除缓存、任务输入/输出、日志与备份，但不能替代白名单和内容检查，也不能移除已经跟踪的文件。真实需求、Excel、cases.json、运行记录及本机备份不得作为公开样例。

## 通过 GitHub 维护

仓库地址：https://github.com/QAFlowStudio/testcase-design-assistant 。在技能目录的父目录中执行以下命令，可将仓库克隆为技能目录；已有同名目录时先备份并检查本地改动，不要直接覆盖：

```sh
git clone https://github.com/QAFlowStudio/testcase-design-assistant.git
```

后续在该仓库目录运行 `git pull --ff-only` 获取已合并更新。开发请新建分支并提交 PR，保持任务输入和输出位于仓库外部。GitHub Actions 对 PR 和 `main` 运行回归测试、Skill 包完整性检查及虚构示例导出，覆盖 Windows / Linux / macOS、Python 3.10 / 3.13；验证是否通过以对应运行记录为准。

`main` 的 PR 和检查要求对仓库所有者同样生效，不允许直接推送、强制推送或删除。外部贡献者通过 Fork 提交 PR，只有仓库所有者具有合并权限；本地开发步骤见 [贡献指南](CONTRIBUTING.md)。
