# Glimpse 8.1 Epics and Stories Adversarial Review Round 2

审查对象：_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md  
审查时间：2026-04-15  
审查背景：基于 ECH 修订后的再次 AR，目标是识别仍然存在的结构性、执行性和治理性问题。

## Findings

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L129) Story 1.2 仍然没有定义适配器导入的幂等策略或重复导入隔离机制。现在只要求记录来源为 adapter，但没有要求按源事件 ID 去重或把重复批次隔离，结果是同一平台结果被重复入账时，后续净利润、风险频率和阶段门槛都会被放大。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L193) Story 2.1 定义了 CEU 的创建、归档和默认候选过滤，但没有定义 CEU 的恢复路径和恢复后关联一致性校验。一个已归档 CEU 如果被恢复，当前 stories 没有要求重新校验其 StrategyCard、平台变体和风险摘要是否仍然成立。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L256) Story 2.3 只定义了“已关联”的查看路径，没有覆盖 CEU 暂未关联任何 Strategy Card 的路径。PRD 要求每个 CEU 最终能追溯到 Strategy Card，但这里没有说明未关联对象在工作台中如何阻断进入执行候选或如何提示补齐。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L334) Story 3.2 把审批终态锁死了，但没有定义审批过期和上下文失效规则。高风险动作如果在旧条件下获批，而执行发生在平台规则、风险等级或资源状态显著变化之后，当前 stories 允许直接拿旧审批继续执行。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L368) Story 3.3 加入了双重确认隔离，但没有把这种职责分离回写到统一权限模型。Story 5.1 仍只有只读观察者、运营者、治理审批者三类角色，没有明确“发起治理动作的人”和“执行二次确认的人”如何在权限上被强制区分。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L405) Story 3.5 现在能识别回退中途失败并冻结恢复，但没有定义冻结后的解锁路径、责任归属和人工处置出口。文档现在能把系统冻结，却没有保证团队能从冻结态可控地回到可维护状态。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L438) Story 4.1 仍然没有把 Architecture 中已经声明的 Experiment 终态完整吸收进验收条件。架构里明确提到 Completed、Stopped、RolledBack 等状态，但 Story 4.1 只覆盖了 Draft、PendingApproval、Running 的阻断路径，导致状态机故事与架构状态机仍未完全对齐。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L467) Story 4.2 虽然阻断了重复归因，但显式共享归因模式仍然是空壳。文档没有规定共享归因时的分摊规则、可见性规则和回放展示方式，这意味着一旦开放共享模式，团队仍然会在结果汇总时发生重复计算或解释冲突。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L496) Story 4.3 只阻止了不完整快照进入阶段门槛判断，但没有阻止其进入 Critic 评分或回放链路。这样会出现“阶段检查不用脏快照，但评价器和复盘仍然继续用脏快照”的分裂语义。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L583) Story 4.6 没有要求回放视图显式展示数据不完整、证据不足、手工/适配器来源差异、共享归因等语义标记。回放中心现在看起来像是“能看历史”，但还不是“能诚实解释历史”。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L616) Story 5.1 的角色模型仍然过粗。既然 stories 已经要求治理动作的双重确认、审批阻断、恢复限制，就至少需要把治理审批和治理确认拆成可检查的权限语义，否则前面的治理规则最后只能靠约定实现。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L707) Story 6.1 没有把“数据不完整”“证据不足”“样本不足”等前面新增的状态纳入阶段门槛计算口径。你已经在净利润、快照、critic、告警里引入了这些中间状态，但阶段门槛检查器仍然只有满足/不满足两值输出，没有定义这些状态如何阻断升级。