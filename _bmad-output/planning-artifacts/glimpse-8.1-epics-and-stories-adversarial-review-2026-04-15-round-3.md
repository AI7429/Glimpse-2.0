# Glimpse 8.1 Epics and Stories Adversarial Review Round 3

审查对象：_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md  
审查时间：2026-04-15  
审查背景：基于第二轮 AR 修订后的再次对抗性复核，目标是确认是否还存在会影响 Sprint Planning 或实施顺序的结构问题。

## Findings

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L423) 与 [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L776) 之间存在新的依赖反转。Story 3.3 已要求双重确认角色隔离，但真正的治理审批/治理确认职责分离要到 Story 5.1 才落地。按当前 Epic 顺序，Epic 3 被描述为底线能力，却依赖 Epic 5 的权限语义才能成立。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L65) FR Coverage Map 已经落后于最新文档内容。适配器幂等、CEU 恢复一致性、审批过期、共享归因、不完整快照下游限制、职责分离、中间状态阻断等新增要求都没有进入覆盖映射，导致后续 Sprint Planning 仍可能按旧覆盖表拆故事。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L49) Requirements Inventory 也没有同步更新。顶层 Additional Requirements 仍停留在上一轮粒度，没有把这次新增的治理和数据完整性约束升级为显式项目要求，文档首页契约与 Story 级细节再次发生漂移。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L763) Story 5.1 内部仍然自相矛盾。验收条件前半句只声明“只读观察者、运营者和治理审批者”三类角色，后半句却要求系统区分“治理审批者或治理确认者”。这说明角色模型尚未真正收口，实施时很容易被简化成三角色而忽略治理确认角色。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L386) Story 3.2 引入了“审批过期与上下文失效”，但没有定义什么叫“显著变化”、由谁判定、基于什么事件源判定。这个规则现在只是一句方向，没有进入可实现级别，实施者会各自定义失效条件，最终导致审批口径不一致。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L535) Story 4.1 虽然补了 Approved、Completed、Stopped、RolledBack 等状态，但仍然没有定义合法迁移表。你已经从“缺状态”变成了“有状态无迁移约束”，这仍不足以支撑实现级状态机故事。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L583) Story 4.2 允许显式共享归因，但没有定义谁有权开启共享归因模式、是否需要审批、以及哪些对象类型允许共享归因。没有权限边界的共享模式，等于重新打开一个新的治理绕行口。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L627) 与 [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L736) 仍然只是“标记”不完整快照和语义缺口，没有定义这些标记是否会在查询接口、比较视图和导出报表中被强制透传。回放层如果显示标记，而 API 与导出层丢掉标记，审计语义仍会断裂。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L881) Story 6.1 新增了中间状态阻断规则，但输出仍然只有“满足或不满足”。文档没有把“硬性不满足”和“证据不足暂不可判定”拆成不同结果类型，阶段门槛检查器因此仍然不是一个足够诚实的判定器。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L158) Story 1.2 只为 adapter 路径定义了幂等与批次隔离，但没有处理 manual 路径的重复事实录入。既然第一阶段明确依赖手工和半自动路径，手工重复录入同样会污染净利润、风险频率和阶段门槛。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L234) Story 2.1 加了 CEU 恢复一致性校验，但没有定义校验失败后的去向。当前只有“不得回到默认执行候选集合”，却没有说明对象应停留在哪个状态、由谁处理、如何重新进入恢复流程。

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L304) Story 2.3 为未关联 CEU 增加了阻断，但没有要求工作台提供待补齐队列或治理视图。结果是文档能阻止坏对象进入候选集合，却没有保证团队能系统性消化这些被阻断对象。