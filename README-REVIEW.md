# ALEN 工作台（评审版）

> 用途：供 ChatGPT 评审的 ALEN 工作台核心代码。原生 Windows 窗口（WinForms）+ 通用 Agent 插件 + 派活引擎。
> 边界：仅本地自用架构；不含任何 API key / cookie / token。

## 文件

| 文件 | 说明 |
|---|---|
| `ALEN-Workbench.ps1` | 原生 Windows 窗口版工作台：左侧固定任务栏（额度总览/协作台/全员会/自动化/任务看板/工具台），中间内容区，右侧任务详情；数据读 outbox 8770 + agent-hub 8790，只读。 |
| `agent-hub.py` | 通用 Agent 插件：本地 HTTP 服务 8790，模型自动换线（接 8789 auto router）、工作控制、额度回指、共享记忆、自主巡检。 |
| `alen-board.html` | 网页版看板：五列任务 + 额度快照，可拉出/收回侧栏、可拖拽拉伸。 |
| `superagent.py` / `kanban.py` / `sources.py` | 派活引擎：Ticket 状态机、SQLite 持久化、GitHub/Gitee/Steam/QQ 接入源。 |
| `policy.json` | Agent 授权配置（off/observe/auto + 角色映射）。 |

## 请评审的重点

1. **架构**：窗口工作台 + 插件服务的分层是否合理？
2. **PowerShell 窗口**：WinForms 布局（SplitContainer + Dock）、事件处理、UTF-8 BOM 铁律。
3. **agent-hub**：本地 HTTP 服务的安全边界（绑定地址、鉴权、只读 vs 写）。
4. **模型自动换线**：免费优先 + 故障切换 + 冷却，是否有更好设计？
5. **可改进点**：你看到的其他问题。

## 注意

- 所有本地路径/端口是架构的一部分（不是敏感数据）。
- 本仓库不含密钥；额度/任务数据来自本机台账，运行时读取。
