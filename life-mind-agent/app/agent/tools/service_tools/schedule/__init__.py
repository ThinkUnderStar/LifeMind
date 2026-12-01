"""
日程插件的工具包（plugin_key = schedule）。

一个插件一个包，包里按子域再分文件：

- items：单条事项的新建、修改、完成、取消、删除与查询统计；
- batch：批量完成 / 批量删除；
- series：重复计划（系列的增删改查）；
- memo：备忘录；
- common：上面四个模块共用的身份解析、格式化与请求体组装。

工具名统一为「插件key_动作」，插件 key 与 account 库 `plugin.plugin_key` 一致。
`service_catalog` 在导入时会校验这个前缀，写错了启动即报错，不会等到用户点了插件才发现。

## 敏感标记

这里反过来标：**只读工具登记在 `READONLY_TOOL_NAMES` 里免确认，其余一律敏感**。
默认值选「敏感」而不是「不敏感」，是因为漏标注的后果不对称——
漏标一个只读工具只是多弹一次确认，漏标一个写操作就是模型可以不经用户同意
直接删掉一条日程。

敏感工具在 `approval_gate` 里会触发 interrupt，用户 approve 才执行；
权限为 full 的用户不弹确认，直接执行（口径见 nodes.py 的 approval_gate）。

## 时间参数

下游服务能识别多种写法（`2026-11-21 09:30`、`2026-11-21T09:30:00`、`2026-11-21`），
但**「明天下午三点」这种自然语言不行**。模型必须先把相对时间换算成绝对时间再传，
换算依据是系统提示词里给出的当前时间。
"""
from typing import FrozenSet

from .batch import schedule_batch_complete, schedule_batch_delete
from .items import (
    schedule_cancel_item,
    schedule_complete_item,
    schedule_create_item,
    schedule_daily_stats,
    schedule_delete_item,
    schedule_get_item,
    schedule_list_items,
    schedule_overview,
    schedule_update_item,
    schedule_upcoming_reminders,
)
from .memo import (
    schedule_memo_create,
    schedule_memo_delete,
    schedule_memo_get,
    schedule_memo_list,
    schedule_memo_update,
)
from .series import (
    schedule_create_series,
    schedule_delete_series,
    schedule_list_series,
    schedule_update_series,
)

# 只读工具（免人工确认）：列表、详情、统计、提醒查询。
# 新增只读工具时必须登记在这里，否则会按敏感处理——宁可多确认一次，不可少确认一次。
READONLY_TOOL_NAMES: FrozenSet[str] = frozenset({
    "schedule_get_item",
    "schedule_list_items",
    "schedule_list_series",
    "schedule_overview",
    "schedule_daily_stats",
    "schedule_upcoming_reminders",
    "schedule_memo_get",
    "schedule_memo_list",
})

# 日程插件提供的全部工具。顺序即 bind_tools 时模型看到的顺序：
# 把「记事情」和「查事情」放前面，「改/删」放后面——前两类是高频入口。
SCHEDULE_TOOLS = (
    schedule_create_item,
    schedule_list_items,
    schedule_get_item,
    schedule_overview,
    schedule_daily_stats,
    schedule_update_item,
    schedule_complete_item,
    schedule_cancel_item,
    schedule_delete_item,
    schedule_batch_complete,
    schedule_batch_delete,
    schedule_upcoming_reminders,
    schedule_create_series,
    schedule_update_series,
    schedule_delete_series,
    schedule_list_series,
    schedule_memo_create,
    schedule_memo_list,
    schedule_memo_get,
    schedule_memo_update,
    schedule_memo_delete,
)

__all__ = [
    "READONLY_TOOL_NAMES",
    "SCHEDULE_TOOLS",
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
