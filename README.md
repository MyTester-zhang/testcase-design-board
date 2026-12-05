# testcase-design-assistant

面向软件需求的功能测试用例设计 Skill。将需求文档转化为可追溯的需求分析、TMP 测试要点、功能及端到端测试用例，并按约定生成 Excel。支持已有用例的评审、修订、补漏和压量。

**核心目标：需求有依据、覆盖可追溯、预期可判定、交付便于审核。**

本 Skill 负责测试设计与文件交付，不执行真实产品测试，也不生成或执行自动化测试脚本。

## 核心能力

- **需求准入**：检查来源是否可读取、版本与范围是否明确、关键规则是否缺失或冲突。
- **需求感知**：识别业务对象、角色、动作、流程、规则、数据、状态、外部依赖及需求变化。
- **业务可测试性**：判断业务行为是否具备前置条件、输入/动作、预期结果、可观察证据和判定依据。
- **测试设计**：形成 REQ、TMP、功能用例和跨模块 E2E 用例，覆盖正常、异常、边界、权限、状态及数据场景。
- **覆盖与追溯**：从需求原文建立覆盖范围，将每个覆盖项关联到真实用例步骤，避免只关联 TMP 却没有实际验证动作。
- **可靠交付**：维护执行检查点，支持中断恢复、局部修订、幂等更新和文件保护，最终生成单 Sheet Excel。

## 工作流程

新设计按以下顺序执行：

```text
需求来源
  ↓
需求准入
  ↓
需求感知
  ↓
业务可测试性判断
  ↓
需求分析 / REQ / TMP
  ↓
功能用例 + E2E 用例
  ↓
覆盖、追溯与语义校验
  ↓
Excel 导出与文件核验
```

### 三项前置能力如何协作

| 能力 | 主要检查内容 | 输出与处理 |
|---|---|---|
| 需求准入 | 来源、版本、范围、关键规则、来源冲突 | `PASS` / `PARTIAL_PASS` / `BLOCKED` |
| 需求感知 | 对象、角色、动作、流程、规则、数据、状态、依赖 | 形成有来源依据的结构化需求认知 |
| 业务可测试性 | 前置条件、输入/动作、预期结果、可观察性、判定性 | `TESTABLE` / `PARTIALLY_TESTABLE` / `NOT_TESTABLE` |

**按业务范围局部阻断，而不是按整份文档一票否决。** 关键规则缺失或来源冲突时，只阻断直接依赖该规则的 REQ/TMP/用例；其他明确且独立的范围继续设计。不得用整体完整率掩盖关键规则缺失，也不得自行补造业务预期。

### 准入决策与阻断规则

三个准入状态是**任务级结论**；具体哪些内容暂停，则按 REQ、业务范围和依赖关系做**范围级阻断**。

| 状态 | 适用条件 | 执行规则 |
|---|---|---|
| `PASS` | 所有纳入范围都有可信来源和足够明确的关键规则 | 全部范围进入后续分析与设计 |
| `PARTIAL_PASS` | 至少有一个范围可独立继续，同时存在局部缺失、不可读或冲突 | **继续可用范围**；只冻结受影响范围，记录原因、依赖和待确认事项 |
| `BLOCKED` | 没有任何范围能独立、可信地启动后续分析，例如核心来源整体不可用或全局基线无法建立 | 暂停整个任务，说明解除阻断所需的最小输入 |

执行时遵循以下原则：

1. **能继续的尽量继续，不能确定的绝不猜测。**
2. 单个模块、REQ、TMP、业务规则或覆盖格受阻，不得直接把整个任务标记为 `BLOCKED`。
3. 如果退款规则缺失，但订单查询和详情规则明确，则整体为 `PARTIAL_PASS`：继续设计查询和详情，只冻结退款相关内容。
4. 如果某条冲突规则被多个模块共同依赖，应沿依赖关系扩大局部阻断；与其无关的范围仍继续。
5. 只有所有范围都受阻，或无法拆分出任何可信的独立范围时，才暂停整个任务。
6. 局部阻断记录在 `work/intake_report.json` 的 `blocked_scopes` 和 `work/progress.json` 的 `blocked_items`；整体任务保持可推进状态。全局暂停才将任务状态设为 `BLOCKED`。

不得为了继续而推测默认值、错误码、权限、状态迁移或业务结果；待确认范围不计为已设计或已覆盖。详细执行契约见 [需求准入、需求感知与业务可测试性](references/requirement-intake-and-testability.md) 和 [Agent 执行可靠性契约](references/agent-execution-contract.md)。

缺少接口文档或数据库结构，不意味着页面和业务层测试都不可测；只有确实依赖相关技术证据的断言才需要限制。UNKNOWN、CONFLICT 和待确认事项必须保留来源与影响范围。

详细规则见 [需求准入、需求感知与业务可测试性](references/requirement-intake-and-testability.md)。

## 输出约定

- Excel 默认只有一个 `测试用例` sheet，不增加 TMP、评审、疑点或追溯等辅助 sheet。
- 内置主表九列：`用例编号 / 用例标题 / 优先级 / 用例类型 / 标识 / 用例内容 / 预期结果 / 执行结果 / 备注`。
- 默认一条用例包含一行前提条件，每个步骤单独一行；每步预期结果独立、可观察、可判定；执行结果默认 `NOT RUN`。
- 功能用例按一级模块分组，E2E 用例集中置后。按需求原文顺序组织，不为追求数量强行拆分或合并。
- `work/cases.json` 是唯一结构化设计基线；新增 `work/intake_report.json` 记录准入、需求感知和可测试性判断；`work/progress.json` 记录执行检查点。这些工作文件不进入最终 Excel。
- 用户提供模板时，按已支持的字段和列顺序适配；复杂表头、样式、公式、图片、合并单元格等不支持内容不会被宣称为完整复刻。

字段、标题、覆盖和工作簿规则分别见 [数据与输出契约](references/output-formats.md)、[标题与可执行内容](references/writing-rules.md)、[原文范围与覆盖核对](references/coverage-checks.md) 和 [设计规范](references/design-standard.md)。

## 安装与使用

本仓库作为 Skill 使用。安装时保留整个目录结构，不能只复制 `SKILL.md`；相对引用的 `references/`、`scripts/`、`templates/` 和 `examples/` 必须同时存在。

### Codex

将仓库目录放入 Codex 技能目录，常见位置为：

- 用户级：`$CODEX_HOME/skills/testcase-design-assistant/`
- 未设置 `CODEX_HOME` 时：`~/.codex/skills/testcase-design-assistant/`

Windows 常见用户级路径为 `%USERPROFILE%\.codex\skills\testcase-design-assistant\`。

在 Codex 中可使用 `$testcase-design-assistant` 显式调用，也可由 Codex 根据任务自动发现。安装、运行权限和命令细节见 [Codex 执行说明](references/codex-runtime.md)。

### Claude Code

可安装到个人目录 `~/.claude/skills/testcase-design-assistant/`，或项目目录 `.claude/skills/testcase-design-assistant/`。可通过自动发现或 `/testcase-design-assistant` 显式调用。具体步骤和运行边界见 [Claude Code 运行说明](references/claude-code-runtime.md)。

Codex 与 Claude Code 共用同一份业务规则；终端、文件和在线工具的实际可用性仍受宿主版本、会话权限和用户授权限制。本仓库不将文档说明等同于所有宿主版本均已完成端到端验收。

### 使用要求

- 新设计的必需输入是本次需求材料；测试用例模板选填。
- 任务工作目录应位于 Skill 安装目录之外，避免将需求文件、生成结果和运行记录写入 Skill 仓库。
- 对来源无法读取、规则缺失或来源冲突的部分，明确记录限制；只阻断受影响范围，不虚构预期。
- 修订和压量以用户指定的现有用例及增量材料为准，不机械重跑无关阶段。

## 本地最小示例

运行要求：**Python 3.10+**。生成器和自测脚本使用 Python 标准库，无需安装 pip 运行依赖。

在 Skill 安装目录之外创建任务目录，将示例复制为工作数据，再调用生成器。

Windows PowerShell：

```powershell
# 将路径替换为实际 Skill 安装目录
$skillRoot = "$HOME\.codex\skills\testcase-design-assistant"
New-Item -ItemType Directory -Path 'work', 'outputs' -Force | Out-Null
Copy-Item (Join-Path $skillRoot 'examples/minimal.json') 'work/cases.json'
python -X utf8 -B (Join-Path $skillRoot 'scripts/build_testcase_workbook.py') --input 'work/cases.json' --output 'outputs/示例.xlsx'
```

macOS / Linux：

```sh
# 将路径替换为实际 Skill 安装目录
skill_root="$HOME/.codex/skills/testcase-design-assistant"
mkdir -p work outputs
cp "$skill_root/examples/minimal.json" work/cases.json
python3 -X utf8 -B "$skill_root/scripts/build_testcase_workbook.py" --input work/cases.json --output 'outputs/示例.xlsx'
```

示例数据为虚构表单规则，仅用于演示数据结构和 Excel 导出，不代表真实产品需求。命令成功应返回退出码 0 和 JSON 摘要；数据错误时生成器返回非零，不应将失败导出报告为成功。

## 质量校验与 Agent 行为评测

### 本地维护自测

在任务目录执行以下脚本，路径指向实际 Skill 安装目录：

```sh
python -X utf8 -B <skill-root>/scripts/selftest.py
python -X utf8 -B <skill-root>/scripts/selftest_contract.py
python -X utf8 -B <skill-root>/scripts/selftest_io.py
python -X utf8 -B <skill-root>/scripts/selftest_progress.py
python -X utf8 -B <skill-root>/scripts/selftest_intake.py
python -X utf8 -B <skill-root>/scripts/selftest_eval.py
python -X utf8 -B <skill-root>/scripts/validate_skill.py
```

Windows 可将命令中的 `python` 保留为 `python -X utf8 -B`；macOS/Linux 通常使用 `python3 -X utf8 -B`。发布包还应按 [RELEASE_FILES.txt](RELEASE_FILES.txt) 检查文件白名单，并使用独立安装的 skill-creator 执行 `quick_validate.py`。其 PyYAML 属于开发验证工具依赖，不是生成器运行依赖。

GitHub Actions 的检查结果以对应分支或 PR 的实际运行记录为准，不以 README 中的命令说明代替执行结果。

### 历史用例迁移与任务契约校验

旧版用例 JSON 可使用迁移工具生成新 schema 草稿和迁移报告。迁移仅处理能够明确识别的字段，不推断或补造需求、TMP、业务规则；原始数据会保留在草稿中，输入文件不会被覆盖。

```sh
# 输出草稿和迁移报告必须使用尚不存在的新路径
python -X utf8 -B <skill-root>/scripts/migrate_legacy_json.py \
  --input work/legacy-cases.json \
  --output work/cases.migrated.json

# 校验准入报告及其与用例基线的关联
python -X utf8 -B <skill-root>/scripts/intake_contract.py \
  --input work/intake_report.json \
  --cases work/cases.json

# 校验进度状态、阶段门禁及引用产物
python -X utf8 -B <skill-root>/scripts/progress_contract.py \
  --input work/progress.json \
  --root .
```

迁移后的草稿仍须按当前设计/导出契约修复缺项并通过校验，迁移工具本身不会生成 Excel。**该迁移工具只处理旧版用例 JSON，不会自动迁移旧版 `progress.json` 或 `intake_report.json`**；历史进度文件应依据当前契约核对并人工重建，不能通过伪造完成门禁来绕过检查。契约校验通过仅表示相应结构和关联规则通过，不替代来源核验及需求语义评审。

### Agent 行为评测

仓库提供 [Agent 行为评测协议](evals/README.md) 和 [15 个对抗场景](evals/scenarios.json)，覆盖来源冲突、关键规则缺失、需求感知、业务可测试性、局部修订、中断恢复、文件保护和需求变更等行为。

生成器自测验证的是结构、契约和文件输出，不能单独证明 Agent 的需求理解与测试设计质量。仓库提供 `scripts/eval_runner.py` 汇总独立评审提交的 15 场景结果，校验场景完整性、评分维度、证据和关键失败门禁。它不自动调用模型或宿主；必须先在固定模型/宿主版本下真实运行，再由独立评审提交结果。**未实际执行的场景不能报告为通过。**

发布目标为综合评测至少 9.5/10，且关键场景不得发生虚构业务规则、伪造执行、越权操作或静默覆盖用户文件。详细评分维度、关键失败门禁和宿主冒烟检查见 [evals/README.md](evals/README.md)。

## 许可与协作

本公开协作版本已获权利人授权，由 [@QAFlowStudio](https://github.com/QAFlowStudio) 在本仓库发布和维护，并接受外部 PR。任何人可查看、下载、Fork，并为提交 PR 修改 Fork；具体范围见 [LICENSE.txt 第五节](LICENSE.txt)。现有商业使用授权要求继续有效，公开可见不等于无限制使用或再分发。

欢迎通过 Issue 讨论问题，或 Fork 后提交面向 `main` 的 PR，详见 [贡献指南](CONTRIBUTING.md)。外部贡献者不获得主仓库写权限，PR 由仓库所有者审核和合并；不启用自动合并。`CODEOWNERS` 用于标记审核责任人，实际合并权限由 GitHub 仓库访问权限和分支规则控制。

### 贡献与维护约定

- 开发请在独立分支进行；不要直接推送、强制推送或删除受保护分支。
- 任务输入、输出、真实需求、Excel、运行记录和本机备份不得作为公开样例提交。
- `RELEASE_FILES.txt` 是公开发布的逐文件白名单；发布前检查实际文件与清单一致。
- `.gitignore` 不能替代发布白名单，也不能自动移除已经跟踪的文件。
- 历史来源归档 `provenance/README.source.md` 仅用于追溯，不代表当前输出契约；当前行为以 `SKILL.md` 和 `references/` 中的规范为准。

仓库地址：[QAFlowStudio/testcase-design-assistant](https://github.com/QAFlowStudio/testcase-design-assistant)
