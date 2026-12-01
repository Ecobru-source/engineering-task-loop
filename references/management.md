# 技能包管理

管理模式只检查技能自身和候选包，不改变业务代码或知识内容。

## 包诊断

```bash
python3 scripts/manage_tool.py doctor --skill-root /path/to/engineering-task-loop --json
```

按脚本中的 REQUIRED 清单检查包文件，检查 scripts 下的 Python 语法和版本格式。它不是模板或行为样本的全面验收。诊断只读。

## 状态检查

按需求选择检查：包状态用 `doctor`；知识层是否存在及协作模式用 `knowledge_tool.py status`。不能把包诊断通过当作知识层或业务验收通过。

## 执行参数与旧版兼容

审查范围使用 `repo_inspect.py diff` 的 `--staged`、`--base`、`--path`；自定义知识目录通过 `knowledge_tool.py --knowledge-dir` 明确传入。重构规模根据本次目标、风险与每步验证结果决定。

从 0.3.0 起移除项目偏好配置及其读写命令。已有 `.engineering-task-loop.json` 保留原样，不读取、不迁移、不删除。首次建库仍须明确授权；后续写页可依据当前任务授权或项目规则中用户明确授予的持续维护范围。写前仍需 dry-run 与同一计划 ID；已有页面更新还需 `expectedSha`。

## 候选版本比较

更新只分为“检查”和“替换”两个动作：

```bash
python3 scripts/manage_tool.py compare-version \
  --skill-root /path/to/current \
  --candidate-root /path/to/candidate \
  --json
```

脚本只比较版本、文件清单和摘要，不下载、不安装、不覆盖。只有用户明确要求更新时，才由宿主提供的可信安装方式替换整个包；替换后重新开始任务以加载新内容。

不得自行编辑技能缓存、后台联网检查或自动迁移未知旧目录。

## 降级

- 缺脚本：保留纯指令模式，说明确定性检查不可用。
- Python 版本不足：不运行脚本，给出只读人工检查路径。
- 候选包不完整：拒绝建议替换并列出缺失项。
