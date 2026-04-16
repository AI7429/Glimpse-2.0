# Story Validation Report: 2-3-ceu-strategy-card-relationship-view

**日期**：2026-04-16  
**目标 Story**：[ _bmad-output/implementation-artifacts/2-3-ceu-strategy-card-relationship-view.md ](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/2-3-ceu-strategy-card-relationship-view.md)  
**验证类型**：Validate Story (VS)

## Validation Verdict

**结果：Pass After Remediation**

该 Story 已完成针对验证意见的修正，当前可以进入 DS。  
原先会导致实现分叉的两个关键缺口已经补齐：关系级依据输出，以及 active CEU 失去有效关联后的确定性治理入口。

## Critical Issues

1. **已修复：双向关联视图原本只能看到对象状态，看不到“为何关联”。**  
原 Story 虽要求记录建立或移除关联的操作者、时间和原因，但读模型只要求返回 Strategy Card 状态、CEU 摘要等对象侧信息，没有要求把 `association_reason` / `associated_at` 带回详情结果。这样 DS 很容易只把关系当作 join 表处理，最终无法回答“这个 CEU 为何被当前策略纳入或排除”。现在已明确：CEU 侧和 Strategy 侧的读模型都必须携带关系级审计信息。

2. **已修复：active CEU 失去有效关联后的治理入口原本不够确定。**  
原 Story 已要求未关联 CEU 不得进入默认执行候选，并要求治理队列可见，但没有规定 active 对象在发现缺少有效关联时应如何进入治理链路。这样 DS 可能只在候选过滤阶段临时拦截，却不更新责任人、时限和治理状态，导致对象长期处于“active 但静默不可用”的模糊状态。现在已明确：系统必须以确定性规则将该对象置入治理阻断状态，并分配 `responsible_party` 与 `review_due_at`。

## Enhancement Opportunities

1. **已吸收：详情侧要显式返回关联完整性标记。**  
验证后已要求为 CEU 详情提供 `association_completeness` 或等价结构，至少表达 `has_valid_association`、`blocking_reason` 和 `missing_items`，避免调用方自行猜测为何被阻断。

2. **已吸收：测试要直接证明治理出口不是静态提示。**  
现在不仅要求验证候选阻断，还要求验证 active CEU 在失去有效关联时会进入明确的治理状态并带有责任人与补齐时限。

## LLM Optimization Notes

1. 当前 Story 的边界已经较清晰，DS 可以聚焦在关系建模、双向查询和治理集成，而不用再临场决定 active 未关联对象的命运。
2. 这次修订的核心不是增加功能点，而是把两个容易被实现成“看起来可用、实际不可治理”的灰区收束为确定性规则。
3. 目前文档密度仍在可接受范围内，没有明显 token 噪声问题。

## Recommendation

**建议直接进入 DS。**

当前 Story 已具备以下开发前提：

- 独立关联模型与双向查询边界明确
- 关系级关联原因与时间已进入读模型要求
- 未关联 CEU 的候选阻断与治理出口已打通
- retired Strategy Card 对关联有效性的影响已明确
- 测试要求已覆盖关系一致性、候选过滤与治理阻断

下一步可直接基于该 Story 进入 dev-story 实现。