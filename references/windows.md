# Windows 执行方式

0.3.1 起统一处理 Windows 的解释器入口、UTF-8 输出与 Git 路径。

## Python 入口

文档中的 `python3` 表示 Python 3.10+ 解释器。Windows 的 `python`、`python3` 可能是不可用的 Microsoft Store 别名。优先使用宿主返回并已验证的 Python 绝对路径。如果已安装 `py` 启动器，可以用下面的 PowerShell 示例取得真实解释器路径；未安装启动器时，将第一行替换为该环境已确认的 Python 绝对路径。

```powershell
$taskLoopPython = (py -3 -c "import sys; print(sys.executable)").Trim()
& $taskLoopPython -c "import sys; assert sys.version_info >= (3, 10); print(sys.version)"
$taskLoopCodexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
$taskLoopSkill = Join-Path $taskLoopCodexHome 'skills\engineering-task-loop'
& $taskLoopPython -X utf8 -B "$taskLoopSkill\scripts\manage_tool.py" doctor --skill-root $taskLoopSkill --json
```

迁移到其他环境时重新确认解释器和技能目录。不要为运行技能修改系统 PATH 或 Windows 应用执行别名。调用脚本时传入明确的项目路径；测试和脚本再启动 Python 时使用 `sys.executable`。

将 Bash 示例转为 PowerShell 时使用同一解释器替换 `python3`，并使用单行或 PowerShell 的续行方式，不能照搬 Bash 的反斜杠续行。

## 编码与文件名

- CLI 的标准输出与错误输出为 UTF-8；捕获输出时明确指定 `encoding='utf-8'`。Git 元数据也按 UTF-8 解码；差异与知识影响检查的文件列表使用 NUL 分隔，以保留中文、空格和制表符。
- 差异正文可能含 GBK 等历史编码。差异摘要仅使用补丁标记统计行数，正文解码时允许替代无法解码的字符；不要把该正文当作逐字源码证据，语义检查仍须读取原文件。
- 通用测试使用 Windows 合法文件名，额外的制表符文件名测试仅在支持的平台运行。Windows 跳过该项应如实报告。
- 执行回归测试可使用：`& $taskLoopPython -X utf8 -B -m unittest discover -s "$taskLoopSkill\tests" -p '*.py' -v`。测试夹具使用临时目录，不批量删除它们。

## 项目边界

运行时遇到工作区权限限制或 Git 信任错误时，按宿主权限流程处理，不修改全局 Git 信任配置。知识目录继续使用项目已有结构和 schema；本补丁不初始化知识层或迁移现有 L1-L4、llm-wiki 内容。
