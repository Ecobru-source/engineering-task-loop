# Engineering Task Loop

给 Codex 用的工程技能。它帮助主 agent 从现有项目中选择新增、复用或修改的实现路径，追踪共享行为的影响，并在项目已授权时保存能让新会话独立接手的功能记录。

## 使用

将本仓库内容放入 Codex 的个人技能目录 `~/.codex/skills/engineering-task-loop/`，使 `SKILL.md` 位于该目录顶层。开启新会话后，可以直接描述需求，例如“普通订单交完后补位太晚了，帮我修好，特殊订单保持现状”。也可以显式使用 `$engineering-task-loop`。

- 新增用户功能或修复共享行为时，主 agent 会核对实际入口、相关消费者和回归用例，按需调用独立复核者。
- 关键意见有分歧时，双方用能区分行为的证据复查。需要产品决定的问题交回用户。
- 已授权维护的知识库会区分用户决定、实际实现、已验证和待验证事项。仅做咨询或只读诊断时保持只读。

## 版本与验证

当前候选版为 **0.4.0-rc.3**。工具脚本使用 Python 3.10 或以上版本；Git 差异和历史检查还需安装 Git。子 agent 能力由宿主提供。

在仓库根目录运行：

```bash
python3 -B scripts/manage_tool.py doctor --skill-root . --json
python3 -B -m unittest discover -s tests -p '*.py'
python3 -B scripts/run_evals.py
```

最后一条命令检查样本格式。真实 agent 的行为验收方法见 [隔离实验说明](evals/behavior-testing.md)，完整工作流程见 [SKILL.md](SKILL.md)。
