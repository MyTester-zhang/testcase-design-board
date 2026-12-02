# Codex 本地执行方式

## 路径与运行时

以下 PowerShell 示例假设任务当前目录是用户工作区。`$boardSkillRoot` 必须指向实际包含本 skill `SKILL.md` 的目录，不依赖任务当前目录，也不修改用户全局配置。默认从 `CODEX_HOME` 推导；未设置时使用当前用户的 `.codex/skills`。如果安装到自定义目录，只需将变量改为该 skill 根目录。

Windows 先检查 `python --version`，要求 Python 3.10+。不可用时检查 `py -3`；在其他系统可检查 `python3`。生成脚本只依赖标准库，不需要安装 openpyxl、pandas、浏览器或 MCP。只有需要读取特定格式或写在线表格时，再使用当前环境实际可用的相应能力。

```powershell
if ($env:CODEX_HOME) {
  $boardSkillRoot = Join-Path $env:CODEX_HOME 'skills/testcase-design-assistant'
} else {
  $boardSkillRoot = Join-Path $env:USERPROFILE '.codex/skills/testcase-design-assistant'
}
$boardTaskRoot = (Get-Location).Path
$boardData = Join-Path $boardTaskRoot 'work/cases.json'
$boardOutputs = Join-Path $boardTaskRoot 'outputs'
New-Item -ItemType Directory -Path $boardOutputs -Force | Out-Null
$env:PYTHONUTF8 = '1'

# `work/cases.json` 使用 schema_version: 1，含 requirements/tmps/cases/open_questions 四个数组
python (Join-Path $boardSkillRoot 'scripts/build_testcase_workbook.py') --input $boardData --output (Join-Path $boardOutputs '测试用例.xlsx')

# 仅供旧 JSON 一次性迁移；退出码 2 表示报告有待补齐项，不代表可导出
python (Join-Path $boardSkillRoot 'scripts/migrate_legacy_json.py') --input '旧文件.json' --output (Join-Path $boardTaskRoot 'work/cases-v1-draft.json')

# 用户模板模式：模板实际路径由用户输入决定，不把内置默认 CSV 当外部模板传入
python (Join-Path $boardSkillRoot 'scripts/build_testcase_workbook.py') --input $boardData --output (Join-Path $boardOutputs '测试用例_用户模板.xlsx') --template (Join-Path $boardTaskRoot '模板.xlsx')

# 只导出在线写入数据；不代表已经写入飞书
python (Join-Path $boardSkillRoot 'scripts/export_feishu_rows.py') --input $boardData --output-dir $boardOutputs --target-link '用户给定的实际表格链接'

# 仅在用户要求时输出附加思维导图
python (Join-Path $boardSkillRoot 'scripts/render_mindmap.py') --input $boardData --output-dir $boardOutputs

# 安装或脚本维护时可运行自检；无需每次设计用例重复执行
python (Join-Path $boardSkillRoot 'scripts/selftest.py')
python (Join-Path $boardSkillRoot 'scripts/selftest_progress.py')
python (Join-Path $boardSkillRoot 'scripts/validate_skill.py')
```

命令逐条检查退出码；校验失败则按 stderr 的 errors 修正后再生成。只有定位文字问题时单独跑 proofread.py，无需例行重复扫描。实际调用时替换示例值，不运行未填好的示例。任务 JSON、临时文件和日志放 `work/`，用户文件放 `outputs/`；不以 skill 安装目录为工作目录，不向该目录输出用例。

macOS/Linux 使用相同参数，改用 `python3 -X utf8 -B`；将 `board_skill_root` 设为实际安装目录，路径始终加双引号。从安装目录之外的任务目录运行：

```sh
mkdir -p work outputs
cp "$board_skill_root/examples/minimal.json" work/cases.json
python3 -X utf8 -B "$board_skill_root/scripts/build_testcase_workbook.py" --input work/cases.json --output 'outputs/测试用例.xlsx'
```

`-B` 可避免在安装目录生成字节码缓存。Python 3.10 为支持下限，维护检查须区分语法检查与该版本真实运行；不能把当前系统的验证结果推定到所有系统。安装后的三个自测入口为 `selftest.py`、`selftest_contract.py`、`selftest_io.py`，全部仅依赖标准库。单独使用 skill-creator 的 quick_validate 时，其 PyYAML 仅为开发工具依赖。

## 生成器能力与交付边界

- 不传 `--template` 才是默认一步一行布局；传任何外部模板均走原 wide 模式（一行一用例）。内置 `default-testcase-template.csv` 是字段示例，不应作为默认命令的 `--template`。
- wide 主表含执行结果字段时默认 NOT RUN，下拉统一 NOT RUN / PASS / FAIL / BLOCK；不复制用户模板的原下拉。步骤与预期按相同序号放入对应列，工作簿仍只含 `测试用例` sheet。
- 模板读取仅保留表头映射与列序，不能据此承诺复制任意原工作簿版式。存在标题行、多层表头、空列或多工作表时，先核对实际读取表头；无法对应时明确列出差异，不能静默改列或宣称完全复刻。
- 正式导出严格要求 `schema_version: 1` 和四个显式清单；三个导出 CLI 共享同一预检，不存在旧格式兼容出稿。基准关系边为用例→TMP、TMP→需求，反向边可以导出，但不创建未提供的记录行。旧 JSON 仅通过 `migrate_legacy_json.py` 另存草稿与报告；补齐后才走正式导出。迁移不会覆盖源/目标，退出码 2 表示报告列出待修复内容，不生成 Excel。
- 本地工作簿及在线行数据都只输出 `测试用例` sheet；不生成隐藏辅助 sheet，实际需求、TMP、疑点、追溯、差集及评审/修订记录保留在任务 `work/` 中。
- 三个导出 CLI 共用 prepare_design：关键字段、结构、编号和引用错误以 errors 阻断、非零退出且不写新文件或覆盖旧文件；--skip-proofread 也不能绕过结构校验。warnings 为需结合材料判断的质量提示；不可判定的预期和无依据规则仍需处理。`advisories` 仅为数量参考，不要求清零或为此拆并；待确认项关联有效疑点后可交付明确部分。
- 文字校对是有限词典与规则检查，不等于证明“零错别字”；结合主代理的语义自检，再描述实际验证范围。
- 组合覆盖依赖显式条件域、排除依据及实际用例映射；证据不足显示未核算，旧自报数与用例数不用于估算。整体含未知/待确认项时 rate 为 null，known_rate 只表示已核算子集。TMP 用例设计覆盖率与需求追溯承接率仅表示设计关联。部分设计也计需求承接，待确认项保留在分母并单列；均不代表执行或通过。JSON `rate`、`requirement_rate` 保留兼容，新增 `metric_labels`、`scope` 和待确认数量说明口径。
- 正式导出成功 JSON 另含 `schema_version: 1` 与 `validation_mode: strict`，便于确认走过唯一正式路径。
- 摘要 `template_support` 说明只读取简单主表字段和列顺序，不复制样式、合并、图片、公式、数据验证、辅助页签及原数据。复杂表头和逐步骤行外部模板须先报告差异，不能静默转为 wide。
- `proofreading` 仅确认脚本是否扫描及其实际范围；主代理另做明显语义与术语检查，不承诺零错误。
- 新设计的 `case_ordering.mode` 为 `module_grouped_source_order`，生成器核对功能模块连续成组、模块内来源顺序、E2E 置后和锚点追溯；历史未启用契约的数据仍为 `legacy_input_order`。本地 Excel 与在线行数据共用预检。E2E 业务分类是否准确仍由内容自检负责。
- 全部规则未定时工作簿仅有 `测试用例` 表头；需求、TMP 和有效疑点保留在内部 JSON，最终回复明确零用例及阻断原因。不得伪造用例填充；零用例且没有有效待确认依据仍报错。
- `export_feishu_rows.py` 不读写网络。仅有导出 JSON/TSV 时报告“写入数据已生成”，不能报告“在线表格已写入”。

## 仅交付 TMP

用户只要求测试要点时，仍用 schema_version 1，提供真实需求、`tmps`、`cases: []` 和 `open_questions` 清单；不得只从泛化疑问造一个空需求行。任务 `work/` 中的调用先运行 `validate_shape(data)`、标准化显式 TMP/需求，再运行 `validate_design(data, [], tmps, reqs, scope="testpoints")`，最后校对并按用户请求生成 Markdown TMP 清单；不创建额外 TMP 工作表。此专用范围不要求已设计 TMP 有用例，但需求和 TMP 关联、待确认依据仍须有效；组合无映射时标未核算。正式完整导出之后不接受这个专用范围来跳过用例追溯。

标题/整格契约由 case_contract.py 经 prepare_design 和最终行数据检查共用于本地及在线导出。运行 scripts/selftest_contract.py 验证九列、结构化标题及150/100边界。 详见 [标题与可执行内容](writing-rules.md)。
