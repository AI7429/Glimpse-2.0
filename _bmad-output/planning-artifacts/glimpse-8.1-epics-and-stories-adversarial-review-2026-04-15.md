# Glimpse 8.1 Epics and Stories 对抗式审查报告

审查对象：[_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md)

1. P0：Epic 顺序与建议执行顺序互相冲突。文档把 Epic 3 定义为试验与评价闭环，把 Epic 4 定义为治理与回退控制层，但建议执行顺序却要求先做 Epic 4 再做 Epic 3。这暴露出当前 Epic 编号不代表依赖顺序，后续 Sprint Planning 很容易按编号误排，进而先做无法独立验证的试验能力或遗漏治理前置。[ _bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md ](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md)

2. P0：Story 没有显式定义技术可交付边界，导致“完成”标准偏虚。多数 Story 只写了业务层 Given/When/Then，但没有明确最小可交付物，例如数据库迁移、领域服务、API、后台视图或审计日志落点。这样会让开发者对同一 Story 的“完成”理解严重不一致。[ _bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md ](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md)

3. P0：多个 Story 把“系统”当成黑盒执行者，但没有区分人工录入与自动采集路径。比如账本录入、市场观察、Experiment 结果归档、观测指标面板都依赖输入来源，可文档没有定义第一阶段哪些数据是人工录入、哪些通过适配器导入、哪些可以延后。这会直接影响实现范围和 Sprint 拆分准确性。[ _bmad-output/planning-artifacts/glimpse-8.1-prd.md ](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md) [ _bmad-output/planning-artifacts/glimpse-8.1-architecture.md ](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md)

4. P0：Story 3.3 的 Critic 评分服务没有把权重治理落成可实现任务。PRD 明确要求权重调整必须记录日期、原因、影响对象、前后数值和复核日期，但 epics/stories 里没有单独 Story 去实现权重配置、权重审计和权重回滚。这意味着核心评价器会缺少治理面板和审计面，违背 8.1 的成立前提。[ _bmad-output/planning-artifacts/glimpse-8.1-prd.md ](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md) [ _bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md ](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md)

5. P1：Story 1.2 与 Story 5.1 的边界不清，容易重复做列表和详情页。前者要求账本录入与查询，后者又要求统一 Workbench 视图骨架，但没有说明账本查询 UI 是在 Epic 1 就交付，还是只做服务层，界面留到 Epic 5。这个重叠会让团队在前期反复返工界面和查询接口。[ _bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md ](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md)

6. P1：Story 2.2 的 Strategy 状态机缺少非法迁移约束的验收。架构文档已经给出状态机迁移规则，但 Story 验收只要求记录原因和历史，没有要求系统阻断非法迁移，比如淘汰直接回主干、无依据直接放量。这会导致状态机最关键的控制面没有被测试覆盖。[ _bmad-output/planning-artifacts/glimpse-8.1-architecture.md ](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md) [ _bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md ](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md)

7. P1：Story 3.2 对 Experiment 结果“自动关联到账本”过度乐观。第一阶段架构强调低复杂度、模块化单体和适配器边界，但 Story 3.2 直接要求自动关联全部执行、经营和风险结果，没有拆出最小可行路径。对于当前阶段，更现实的顺序应是先支持可追溯的手工或半自动关联，再逐步自动化。[ _bmad-output/planning-artifacts/glimpse-8.1-architecture.md ](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md)

8. P1：Epic 4 缺少“禁止自动化事项”的显式实现 Story。业务基线明确列出了禁止自动执行的事项，例如修改硬边界、关闭 kill switch、删除风险账本、覆盖主策略档案，但当前拆解只覆盖审批、熔断和恢复，没有专门 Story 来实现这些硬禁止规则和权限防线。[ _bmad-output/planning-artifacts/glimpse-8.1-business-plan.md ](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-business-plan.md) [ _bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md ](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md)

9. P1：Epic 5 把 Workbench、Archive、Stage Gate、Observability 打包在一起，范围偏大。这里混合了后台导航、档案中心、阶段门槛检查和系统观测，技术实现性质差异很大。作为一个 Epic，它太像“收尾杂项”，容易在 Sprint 中膨胀或被整体推迟，导致关键可视化与治理视图一起滞后。

10. P2：Requirements Coverage Map 过于粗粒度，无法证明 PRD 关键要求被完整覆盖。当前只映射到 Epic 层，没有映射到 Story 层，也没有覆盖诸如统一人工小时费率、权重治理、禁止自动化事项、角色冲突处理规则等关键约束。到 readiness 检查阶段，这会成为“看起来都覆盖了，实际上缺口很多”的假象。[ _bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md ](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md)

11. P2：Story 没有明确测试责任和测试类型。8.1 的成立高度依赖状态机、审批阻断、熔断、回退、评价和回放，这些都不是单纯单元测试能覆盖的，但文档没有区分哪些 Story 至少需要单元测试、集成测试或回放验证。这会让“通过验收”停留在文字层，而不是实际质量门槛层。

12. P2：没有显式为 State Snapshot 建模和交付。架构文档已经把状态建模器和状态快照视为主循环核心，但 epics/stories 里没有单独 Story 去实现 State Snapshot 的生成、存储、查询和回放复用。结果是 Model 与 Evolve 两步会继续依赖临时汇总逻辑，削弱回放和阶段检查的稳定性。[ _bmad-output/planning-artifacts/glimpse-8.1-architecture.md ](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md)