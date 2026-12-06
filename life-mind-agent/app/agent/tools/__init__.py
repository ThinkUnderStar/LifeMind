"""
Agent 工具包。

外部统一从 `app.agent.tools` 导入，不要直接写内部模块路径（如
`app.agent.tools.agent_tools.memory`）：按职责拆文件时，调用方不用跟着改。

两个子包：
- agent_tools：agent 自身的内置工具（记忆读写、任务清单、联网搜索），
  不属于任何服务插件，所有用户都可用；内部再按 memory / tasks / web 分开；
- service_tools：组件服务工具，**一个插件一个子包，子包名 = 插件 key**
  （现在是 `schedule/`、`health/`，将来 `bill/` 同构）；
  各子包自己导出工具集合与只读名单，由子包内的 `PLUGIN_TOOLS` 汇总登记，
  `service_catalog` 只做别名，不再另写一份清单。
  只有用户启用该插件时才会把对应工具绑定给模型。

工具对象本身不必都从本包取，但同包内模块之间（以及 service_catalog）请走这里，
这样新增插件时只需要在下面补一段导出。
"""
from app.agent.tools.agent_tools import (
    USER_MEMORY_ITEM_MAX_CHARS,
    USER_MEMORY_MAX_ITEMS,
    USER_MEMORY_NAMESPACE,
    USER_MEMORY_TIME_FORMAT,
    delete_user_memory,
    describe_user_memory_delete,
    recall_memory,
    save_user_memory,
    search_knowledge_base,
    update_tasks,
    web_search,
)
from app.agent.tools.service_tools import (
    BILL_TOOLS,
    HEALTH_TOOLS,
    READONLY_TOOL_NAMES,
    SCHEDULE_TOOLS,
    bill_cashflow,
    bill_create,
    bill_get,
    bill_list,
    bill_pending_cancel,
    bill_pending_confirm,
    bill_pending_create,
    bill_pending_list,
    bill_pending_update,
    bill_reverse,
    bill_stats,
    bill_update,
    health_save_record,
    health_send_care_notice,
    schedule_batch_complete,
    schedule_batch_delete,
    schedule_cancel_item,
    schedule_complete_item,
    schedule_create_item,
    schedule_create_series,
    schedule_daily_stats,
    schedule_delete_item,
    schedule_delete_series,
    schedule_get_item,
    schedule_list_items,
    schedule_list_series,
    schedule_memo_create,
    schedule_memo_delete,
    schedule_memo_get,
    schedule_memo_list,
    schedule_memo_update,
    schedule_overview,
    schedule_update_item,
    schedule_update_series,
    schedule_upcoming_reminders,
)

__all__ = [
    # 用户级记忆的命名空间与容量约束：nodes.py 读取记忆时要与写入侧用同一份
    "USER_MEMORY_NAMESPACE",
    "USER_MEMORY_TIME_FORMAT",
    "USER_MEMORY_ITEM_MAX_CHARS",
    "USER_MEMORY_MAX_ITEMS",
    # 内置工具对象
    "save_user_memory",
    "delete_user_memory",
    "describe_user_memory_delete",
    "update_tasks",
    "recall_memory",
    "search_knowledge_base",
    "web_search",
    # 日程插件：工具集合与只读名单（service_catalog 直接用这两个登记）
    "SCHEDULE_TOOLS",
    "READONLY_TOOL_NAMES",
    # 健康插件：工具集合、指标记录与关怀提醒（plugin_key = health）
    "HEALTH_TOOLS",
    "health_save_record",
    "health_send_care_notice",
    # 账单插件：工具集合（plugin_key = bill）
    "BILL_TOOLS",
    "bill_create",
    "bill_list",
    "bill_stats",
    "bill_update",
    "bill_reverse",
    "bill_get",
    "bill_pending_create",
    "bill_pending_list",
    "bill_pending_update",
    "bill_pending_confirm",
    "bill_pending_cancel",
    "bill_cashflow",
    "schedule_create_item",
    "schedule_update_item",
    "schedule_complete_item",
    "schedule_cancel_item",
    "schedule_delete_item",
    "schedule_batch_complete",
    "schedule_batch_delete",
    "schedule_create_series",
    "schedule_update_series",
    "schedule_delete_series",
    "schedule_list_series",
    "schedule_get_item",
    "schedule_list_items",
    "schedule_overview",
    "schedule_daily_stats",
    "schedule_upcoming_reminders",
    "schedule_memo_create",
    "schedule_memo_update",
    "schedule_memo_delete",
    "schedule_memo_get",
    "schedule_memo_list",
]
