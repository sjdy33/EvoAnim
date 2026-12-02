# 工作流与实验记录

## Episode

LangGraph 按顺序生成 JSON、校验、渲染、分析几何、评价视觉并记录 Episode。生成器接收基础 Prompt 与当前 Skill Prompt。JSON Schema、Pydantic 和运行时引用检查拒绝超出白名单的资产、动作与参数。失败时修复提示包含原始输出与诊断，重试由阶段设置限制。

每个 Episode 目录包含任务、Skill Prompt、版本和种子、生成响应、Scene JSON、MP4、抽帧拼图、Telemetry、客观报告、评分和执行记录。Remotion 使用固定的软件光栅化模式输出无损帧，FFmpeg 按帧号顺序单线程编码。渲染在临时目录完成后提交，运行完整性由渲染收据检查。实验节点用原子替换写入 JSON，并使用唯一 Episode ID 写入 SQLite。模型请求在发送前登记，恢复时可复用已保存响应。若请求已发出但响应未落盘，原尝试保留在预算内，重试使用新编号。

## Evolution

`collect_episodes` 收集 Champion 样本，`analyze_failures` 在独立种子中查找重复问题，并用实际 Scene DSL 区分模型规划缺陷与其它执行错误。VLM 的高置信观测可以补充几何证据。Evolver 从已知规划问题生成通用动画规则，保存观察、修正假设、目标指标和回归风险。冻结 Prompt 的副本和指纹随 Campaign 保存。

SQLite Prompt Registry 保存不可覆盖的文本与历史。补丁只能添加到 Animation Skill 中的既有章节。相同规则及同一版本链中已变更的同类指标会被拒绝。自动回滚保留 Candidate 文件，Champion 指针保持在通过验证的版本。手动回滚记录操作，可将指针移回祖先版本。

A/B 使用独立却配对的种子。关键门槛包括配对完整度、VLM 版本一致、平均评分增益、目标指标改善、胜率、客观约束与 VLM 硬约束回归。相同固定任务用于基线和候选。Mock A/B 用可复现的脚踏缺陷验证业务流程，评分记录明确标注为 Mock。

## 恢复与审计

`data/checkpoints.sqlite3` 保存 LangGraph 检查点，`data/experiments.sqlite3` 保存运行和调用额度，`data/prompts/<track>/` 保存版本注册表。`runs/<campaign>/campaign.json` 记录任务、模型模式、版本指纹、配置与预算。各回合目录中的 `findings.json`、`patch.json`、`comparison.json` 和 `decision.json` 关联到 Episode ID。

`--resume <campaign>` 继续相同的流程。已结束的 Campaign 会返回原摘要。同一 Campaign 同时只能有一个执行实例，版本晋升在 SQLite 事务内检查当前 Champion，避免覆盖并发产生的新版本。
