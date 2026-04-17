# Epic 5 Context: 建立工作台与策略档案层

## Goal

Epic 5 的目标是把前四个 Epic 已落地的账本、对象、实验、评价与治理能力整合为统一工作台入口，并为后续档案中心、阶段门槛和观测面板提供一致的权限与导航骨架。第一条 story 不追求完整 UI，而是先把统一导航、五角色权限矩阵和治理职责分离收口为稳定后端契约。

## Stories

- Story 5.1: 实现基础 Workbench 导航与权限骨架
- Story 5.2: 实现核心对象操作视图
- Story 5.3: 实现策略档案中心

## Requirements & Constraints

- 默认采用后台工作台形态，优先确保信息密度、检索效率和审计可见性。
- 治理审批与治理确认必须是可检查的独立权限语义；Story 3.3 已在治理层落最小 capability，Story 5.1 负责把它暴露到工作台角色模型中。
- 共享归因、权重治理、受保护动作等治理能力都不能通过工作台角色绕开既有 Approval / Control 约束。
- 当前仓库没有前端框架，因此 5.1 第一版应先交付服务层导航和权限中间层，而不是硬做 UI。

## Technical Decisions

- 新增独立 workbench 模块，承载角色、导航项、权限矩阵与用户角色分配。
- 优先复用 Control 模块的 GovernanceCapability 作为治理能力基础语义，而不是再发明第二套 capability 枚举。
- Workbench 第一版通过只读导航项和权限检查服务暴露“基础界面骨架”，为 5.2 的对象视图和 5.3 的档案中心提供统一入口。

## Cross-Story Dependencies

- 5.1 直接依赖 3.3 已稳定的治理发起/审批/确认 capability 语义，以及 4.x 已完成的 Experiment / Snapshot / Critic / Replay 模块。
- 5.2 依赖 5.1 的导航和权限骨架来暴露对象列表/详情与编辑入口。
- 5.3 依赖 5.1 的权限骨架和 2.x/4.x 的策略、实验、回放事实层来建设档案中心。