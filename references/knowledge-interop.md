# 既有 Unity 知识层兼容协议

当项目同时具有 `Assets/`、`Packages/manifest.json`、`ProjectSettings/`，并存在 `Docs/AgentKnowledge/` 时，进入协作模式。

## 所有权边界

本技能可以：

- 读取 `SCHEMA.md`、`index.md`、`log.md`；
- 在 `entities/`、`concepts/`、`comparisons/`、`queries/`、`decisions/` 中创建或更新人工知识页；
- 按现有 schema 使用标题、日期、类型、标签、来源和置信度；
- 在自己的人工索引标记块中维护条目；
- 维护 `concepts/manual-knowledge-hub.md`，用于人工页之间的双向导航；
- 追加自己的知识维护日志。

本技能不得：

- 修改 `AGENTS.md` 中由其他工具管理的 Unity 知识标记块；
- 修改 `.rgignore` 中由其他工具管理的 Unity 忽略标记块；
- 覆盖 `home.md`、`project-map.md`、`module-index.md`、`code-roadmap.md`、`scene-index.md`、`config-index.md`；
- 修改 `raw/scans/` 中已经生成的扫描记录；
- 改写 `index.md` 中其他工具的生成索引块；
- 把静态路线图当作已验证的业务事实。

## 首次进入

依次读取：

1. `Docs/AgentKnowledge/SCHEMA.md`；
2. `Docs/AgentKnowledge/index.md`；
3. `Docs/AgentKnowledge/log.md` 最近条目；
4. 与任务相关的路线图或人工知识页；
5. 页面引用的源码、场景、预制体、数据对象或配置。

如果 schema 与本参考冲突，以项目内 schema 为准，并在写入前说明差异。

## 置信度

- 静态扫描、路径或命名推断保持中等置信度；
- 只有读取了具体来源并核对调用关系后才能标为高置信度；
- 弱假设或待确认问题使用低置信度；
- 不因页面由工具生成就自动提升置信度。

## 初始化兼容

知识目录不存在时，本技能的 `init` 可以创建兼容的最小结构，但不会创建 Unity 路线图、扫描文件、`AGENTS.md` 标记块或 `.rgignore` 标记块。以后其他 Unity 初始化工具运行时，必须能够补充这些专属内容而不覆盖已存在的人工页面。

知识目录已经存在但缺少关键根文件时，只报告“不完整”，不自动补齐；先让用户决定由哪个工具继续管理。

## 索引共存

本技能只维护：

```markdown
<!-- BEGIN ENGINEERING TASK LOOP MANUAL INDEX -->
...
<!-- END ENGINEERING TASK LOOP MANUAL INDEX -->
```

标记块以外的内容以及其他生成块必须逐字保留。
