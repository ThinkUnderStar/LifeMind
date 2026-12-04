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
│   ├── care.py      发一条关怀提醒（唯一一个主动打断用户的通知）
│   └── common.py    身份解析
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

from .health import HEALTH_TOOLS
from .health import READONLY_TOOL_NAMES as HEALTH_READONLY_TOOL_NAMES
from .health import health_send_care_notice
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
}

# 只读工具名（免人工确认）。判断「要不要确认」只看工具名，调用方不必先知道它属于哪个插件，
# 所以这里取各插件只读名单的并集；新增插件时把它的只读集合也并进来。
READONLY_TOOL_NAMES: FrozenSet[str] = (
        SCHEDULE_READONLY_TOOL_NAMES | HEALTH_READONLY_TOOL_NAMES
)

__all__ = [
    "PLUGIN_TOOLS",
    "READONLY_TOOL_NAMES",
    "SCHEDULE_TOOLS",
    "HEALTH_TOOLS",
    "health_send_care_notice",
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
