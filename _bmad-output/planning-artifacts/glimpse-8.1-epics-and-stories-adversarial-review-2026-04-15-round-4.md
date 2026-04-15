# Glimpse 8.1 Epics and Stories Adversarial Review Round 4

审查对象：_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md  
审查时间：2026-04-15  
审查背景：基于第三轮 AR 修订后的再次复核，目标是确认剩余问题是否仍会影响 Sprint Planning 或实施口径一致性。

## Findings

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L148) Story 1.2 仍然只给 adapter 路径定义了重复事实隔离，manual 路径没有同等去重或冲突提示。第一阶段明示依赖手工和半自动路径，但手工重复录入同样会污染统一账本。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L247) Story 2.1 加入了 CEU 恢复一致性校验，但仍没有定义校验失败后的归属状态、补救责任和重试入口。对象被挡在默认候选集合外之后，文档没有定义它去哪。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L304) Story 2.3 能阻断未关联 CEU 进入默认执行候选，但仍未要求提供待补齐队列、治理视图或补齐 SLA。这样只能拦住坏对象，不能系统性清理坏对象。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L394) Story 3.2 现在定义了“显著变化”的示例，但仍没有时间型审批过期规则。一个环境完全不变但已过长时间的高风险批准，在当前 stories 中仍可以无限期复用。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L394) Story 3.2 也没有定义“显著变化”由哪个事件源或哪个角色最终裁定。现在只给了条件示例，没有裁定机制，实施者仍可能各写各的失效口径。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L441) 与 [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L799) 之间仍有权限语义残缺。Story 3.3 说最小治理权限语义包含治理发起、治理审批、治理确认三类能力，但 Story 5.1 的工作台角色只显式落了治理审批者和治理确认者，没有把治理发起单独体现在角色矩阵或界面责任中。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L564) Story 4.1 的合法迁移表仍与前文冲突。你前面明确要求中高风险 Experiment 必须先进入 PendingApproval，但这里又允许 Draft 直接转 Approved，没有说明这是仅限低风险还是审批已外部完成的例外路径。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L619) Story 4.2 允许共享归因，却仍没定义开启共享归因需要什么权限、是否需要审批、以及哪些对象或账本类型允许共享。共享模式现在仍是一个治理边界未封口的能力。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L772) Story 4.6 只要求回放层展示语义标记和解释，但没有要求查询接口、导出报表和外部消费层强制透传这些标记。UI 诚实不等于系统诚实。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L919) Story 6.1 把数据不完整、证据不足、样本不足视为升级阻断条件，但输出仍只有“满足/不满足”。没有“不可判定”或“证据不足待补齐”这种第三种结果，阶段门槛判断仍然过于粗糙。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L500) Story 3.5 增加了冻结解锁规则，但仍未定义解锁后的目标状态。系统解除冻结后是回到待恢复、待回退、人工接管还是正常运行，文档仍未给出稳定出口。