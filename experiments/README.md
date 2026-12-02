# 本地实验

运行 `python -m evoanim.cli evolve` 创建一个实验。实验日志和媒体写入 `runs/<campaign>/`。SQLite 保存执行记录、模型请求额度和 LangGraph 检查点。每个模型组合在 `data/prompts/` 中有独立的 Prompt 版本。

`--mock-ab` 使用内置的踩踏缺陷，配合实际视频渲染测试比较与晋升。其 Prompt 版本独立保存。默认 Mock 生成完整绑定的场景，用于验证工作流，也可能得到 `NO_CHANGE`。
