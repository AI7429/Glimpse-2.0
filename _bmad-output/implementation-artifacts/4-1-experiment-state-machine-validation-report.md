# Story Validation Report: 4-1-experiment-state-machine

**日期**：2026-04-17  
**目标 Story**：[ _bmad-output/implementation-artifacts/4-1-experiment-state-machine.md ](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-1-experiment-state-machine.md)  
**验证类型**：Validate Story (VS)

## Validation Verdict

**结果：Pass After Remediation**

该 Story 在验证过程中发现 2 个会直接影响 DS 一致性的关键缺口，并已在故事文件中修正。修正后，4.1 已具备进入 DS 的上下文质量。

## Critical Issues

1. **已修复：原 Story 虽然要求“查看状态流转”，但没有把它落成显式历史/审计交付，DS 仍可能只覆盖写当前状态。**  
当前故事已经定义了完整状态集合与合法迁移，但如果不把“状态流转历史或等价审计轨迹”写进模型、持久化和测试要求，开发代理完全可能只在 Experiment 主表上覆盖 `status` 字段，从而让“查看其状态流转”退化为查看当前状态。现在已明确：必须新增状态流转历史或等价审计模型、保持与主记录更新同事务写入，并新增对应历史查询与测试要求。

2. **已修复：PRD 要求 Experiment 结束后必须形成明确结论或标记数据不足，但原 Story 只把 execution_result / critic_conclusion 当作预留字段，没有把终态出口写成强约束。**  
如果这一点不固化，DS 很容易把 Completed / Stopped 仅实现成“状态结束”，却不要求 `execution_result`、`critic_conclusion` 或 `data-insufficient` 之一存在，最终生成大量已结束但无结论的记录。现在已明确：Completed / Stopped 终态必须满足 `execution_result`、`critic_conclusion` 或 `data_insufficient` 三选一，并新增负向测试锁定这条规则。

## Enhancement Opportunities

1. 当前 Story 已把高风险上线治理边界写清楚，DS 阶段应继续避免在 Experiment 模块内部复制 Approval 状态机，而是只消费既有审批结果。

2. 当前 Story 已将结果归档、State Snapshot 和 Critic 评分明确划到后续 stories，DS 阶段应继续保持 4.1 为最小后端骨架，不提前扩张范围。

## LLM Optimization Notes

1. 本次 remediation 的主要价值是防止开发代理把“状态机故事”实现成只有一个主表状态字段的简化版本。
2. 另一个关键价值是把 PRD 的“结束必须有结论或数据不足出口”从说明性文字升级为可执行任务与测试约束。
3. 修正后，Acceptance Criteria、Tasks、Technical Requirements 与 Testing Requirements 在终态语义和可审计性上已对齐。

## Recommendation

**建议直接进入 DS。**

当前 Story 已具备以下开发前提：

- 完整状态集合、合法迁移矩阵与中高风险审批前置规则已明确
- “查看状态流转”已收敛为必须存在历史/审计轨迹的实现级要求
- Completed / Stopped 的结论出口已固化为 execution_result / critic_conclusion / data_insufficient 三选一
- 高风险上线继续绑定现有 ProtectedActionService / ApprovalService 治理边界
- 文件落点、测试归属与当前仓库模式已说明，无明显阻塞性缺口