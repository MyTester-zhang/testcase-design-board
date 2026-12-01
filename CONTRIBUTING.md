# 贡献指南

欢迎提交问题反馈和 PR。本仓库由 @MyTester-zhang 维护，外部贡献者通过 Fork 参与。主仓库不向贡献者开放写入或合并权限；PR 由仓库所有者决定是否合并，不启用自动合并。

所有修改（包括仓库所有者在本地开发的修改）均须通过其他分支向 `main` 提交 PR。`main` 禁止直接推送、强制推送和删除，所有者也不能绕过 PR 与自动检查要求；仅所有者可执行合并。

## 提交步骤

1. 阅读 [LICENSE.txt](LICENSE.txt)，确认你拥有提交内容所需权利，并同意第五节的公开协作与贡献条款。
2. Fork 本仓库，从最新 `main` 创建功能分支；每个 PR 聚焦一个问题。
3. 修改必要的技能、参考文档或脚本。规则变化同步更新引用、示例和变更记录；有逻辑变化时补充能暴露实际回归的测试。
4. 运行下方检查，向本仓库的 `main` 提交 PR，说明触发条件、修改后的行为及验证结果。
5. 等待维护者审核；根据反馈修改分支。提交 PR 或通过 CI 均不会自动获得合并权限。

仓库所有者在本地维护时，可使用以下流程（分支名按实际改动命名）：

```sh
git switch main
git pull --ff-only
git switch -c improve/example-change
git add <本次修改的文件>
git commit -m "Describe the change"
git push -u origin improve/example-change
```

随后在 GitHub 创建目标为 `main` 的 PR；检查通过、讨论解决且分支保持最新后，由所有者合并。不要执行 `git push origin main`。

## 本地验证

要求 Python 3.10+，生成器和自测仅依赖标准库。在仓库根目录执行：

```sh
python -X utf8 -B scripts/selftest.py
python -X utf8 -B scripts/selftest_contract.py
python -X utf8 -B scripts/selftest_io.py
python -X utf8 -B scripts/build_testcase_workbook.py --input examples/minimal.json --output outputs/example.xlsx
```

部分系统使用 `python3` 或 `py -3`。若修改技能入口，可另用独立安装的 skill-creator 执行 `quick_validate.py`；它及其 PyYAML 开发依赖不属于生成器运行依赖。

## 内容与兼容性

- 不提交真实需求、客户数据、测试交付物、凭据、运行日志或本机备份；示例使用虚构数据。
- 遵守 [RELEASE_FILES.txt](RELEASE_FILES.txt) 的文件范围，新增维护文件时同步白名单。
- 功能用例按模块连续成组，模块顺序取需求首次来源位置，模块内按章节和条目；E2E 集中放后。按业务链路分类，不能仅凭多个需求引用判为 E2E。
- 保持九列、单个“测试用例” sheet 及既有字段、追溯与导出契约；兼容性变更说明迁移方式。
- 保留版权、许可与历史来源。Issue 和 PR 中也不得粘贴私密业务材料。

`CODEOWNERS` 表达审核归属，GitHub 权限配置决定谁能写入和合并；不要将前者视为权限控制。
