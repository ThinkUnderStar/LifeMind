"""
组件服务工具包：一个插件一个子包，子包名等于插件 key。

## 布局

```
service_tools/
├── schedule/        日程插件（plugin_key = schedule）
│   ├── items.py     单条事项的增删改查与统计
│   ├── batch.py     批量完成 / 批量删除
│   ├── series.py    重复计划
│   ├── memo.py      备忘录
│   └── common.py    上面四个共用：身份解析、格式化、请求体组装
├── health/          健康插件（plugin_key = health）
│   ├── record.py    聊天里提到的身体指标静默落一条
│   ├── records.py   查历史身体状况与情绪日记（只读）
│   ├── care.py      发一条关怀提醒（唯一一个主动打断用户的通知）
│   └── common.py    身份解析
├── bill/            账单插件（plugin_key = bill）
│   ├── bills.py     正式账单：记一笔、改、红冲、查、统计
│   ├── pending.py   待确认账单与现金流预演
│   ├── subscription.py  订阅哨兵：周期扣款的增删改查、取消、跳过本期、到期扫描
│   └── common.py    身份解析、金额/方向归一化、日期校正、格式化
└── （下一个插件在这里新建同名子包）
```

子包名必须与 account 库 `plugin.plugin_key`、`service_catalog.SERVICE_TOOLS` 的键
三者一致：工具名前缀、插件归属、前端面板路由都从这一个字符串派生。

与 `agent_tools` 包的区别：那里的工具是 agent 自己的能力（记忆、任务、联网），
任何用户都有；这里的每个工具都归属某个插件，只有用户启用该插件时才会被绑定进模型。

## 这个 `__init__` 只做聚合，不写工具

它把每个插件子包的「工具集合 + 只读名单」向上汇总，让 `app.agent.tools` 与
`service_catalog` 不必知道子包叫什么。新增插件只有两步：
在自己的子包里导出 `XXX_TOOLS` 与只读名单，然后在这个文件里加两行导入、
在 `PLUGIN_TOOLS` 里加一行登记。
"""
from typing import Dict, FrozenSet, Tuple

from langchain_core.tools import BaseTool

from .previews import TOOL_PREVIEWS

from .bill import BILL_TOOLS
from .bill import READONLY_TOOL_NAMES as BILL_READONLY_TOOL_NAMES
from .bill import (
    bill_cashflow,
    bill_create,
    bill_delete,
    bill_get,
    bill_list,
    bill_pending_cancel,
    bill_pending_confirm,
    bill_pending_create,
    bill_pending_list,
    bill_pending_update,
    bill_reverse,
    bill_stats,
    bill_subscription_cancel,
    bill_subscription_create,
    bill_subscription_delete,
    bill_subscription_get,
    bill_subscription_list,
    bill_subscription_renew,
    bill_subscription_scan,
    bill_subscription_update,
    bill_update,
)
from .health import HEALTH_TOOLS
from .health import READONLY_TOOL_NAMES as HEALTH_READONLY_TOOL_NAMES
from .health import (
    health_list_emotions,
    health_list_records,
    health_save_record,
    health_send_care_notice,
)
from .schedule import READONLY_TOOL_NAMES as SCHEDULE_READONLY_TOOL_NAMES
from .schedule import SCHEDULE_TOOLS
from .schedule import (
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

# 插件 key → 该插件的全部工具。service_catalog 用它把用户启用的插件映射成工具集。
PLUGIN_TOOLS: Dict[str, Tuple[BaseTool, ...]] = {
    "schedule": SCHEDULE_TOOLS,
    "health": HEALTH_TOOLS,
    "bill": BILL_TOOLS,
}

# 只读工具名（免人工确认）。判断「要不要确认」只看工具名，调用方不必先知道它属于哪个插件，
# 所以这里取各插件只读名单的并集；新增插件时把它的只读集合也并进来。
READONLY_TOOL_NAMES: FrozenSet[str] = (
        SCHEDULE_READONLY_TOOL_NAMES | HEALTH_READONLY_TOOL_NAMES | BILL_READONLY_TOOL_NAMES
)

__all__ = [
    "PLUGIN_TOOLS",
    "TOOL_PREVIEWS",
    "READONLY_TOOL_NAMES",
    "SCHEDULE_TOOLS",
    "HEALTH_TOOLS",
    "BILL_TOOLS",
    "health_save_record",
    "health_send_care_notice",
    "health_list_records",
    "health_list_emotions",
    "bill_create",
    "bill_list",
    "bill_stats",
    "bill_update",
    "bill_reverse",
    "bill_delete",
    "bill_get",
    "bill_pending_create",
    "bill_pending_list",
    "bill_pending_update",
    "bill_pending_confirm",
    "bill_pending_cancel",
    "bill_cashflow",
    "bill_subscription_create",
    "bill_subscription_update",
    "bill_subscription_cancel",
    "bill_subscription_renew",
    "bill_subscription_list",
    "bill_subscription_get",
    "bill_subscription_delete",
    "bill_subscription_scan",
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
    "schedule_memo_list",
    "schedule_memo_get",
    "schedule_memo_update",
    "schedule_memo_delete",
]
