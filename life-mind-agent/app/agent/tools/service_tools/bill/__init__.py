"""
账单插件的工具包（plugin_key = bill）。

一个插件一个包，子包名 = 插件 key，工具名统一「bill_动作」。
`service_catalog` 在导入时校验这个前缀，写错了启动即报错。

分三个文件：
- bills：正式账单（记一笔、改、红冲、删刚记错的、查、统计）；
- pending：待确认账单（声明、改、确认转正、取消、查）与现金流预演；
- subscription：订阅哨兵（周期扣款的增删改查、取消、跳过本期、到期扫描）。

## 敏感标记

写操作（create/update/reverse/pending_*/subscription_create/update/cancel/
renew/delete）默认敏感，执行前由 approval_gate 弹确认卡；
只读的八个登记在 READONLY_TOOL_NAMES 里免确认。

账单这一路没有 health 那种「一律直接调用」的豁免——钱相关操作必须先给人看。
订阅的 cancel/renew 也算写：一个改状态、一个推扣款日，都会影响后面的现金流预演。

## 面板映射

前端账单页三个模块（账单 / 订阅哨兵 / 待确认）都已经实现，
`service_catalog` 的 SERVICE_UI_VIEWS 与 _TOOL_UI 负责把工具执行结果
路由到对应分段并带上日期，用户不用自己找。
"""
from typing import FrozenSet

from .bills import (
    bill_create,
    bill_delete,
    bill_get,
    bill_list,
    bill_reverse,
    bill_stats,
    bill_update,
)
from .pending import (
    bill_cashflow,
    bill_pending_cancel,
    bill_pending_confirm,
    bill_pending_create,
    bill_pending_list,
    bill_pending_update,
)
from .subscription import (
    bill_subscription_cancel,
    bill_subscription_create,
    bill_subscription_delete,
    bill_subscription_get,
    bill_subscription_list,
    bill_subscription_renew,
    bill_subscription_scan,
    bill_subscription_update,
)

# 只读工具（免人工确认）：查账、统计、现金流预演、待确认清单、订阅清单与哨兵扫描。
# 订阅的 cancel/renew/delete 都是写操作，不在这里。
READONLY_TOOL_NAMES: FrozenSet[str] = frozenset({
    "bill_get",
    "bill_list",
    "bill_stats",
    "bill_pending_list",
    "bill_cashflow",
    "bill_subscription_list",
    "bill_subscription_get",
    "bill_subscription_scan",
})

# 账单插件提供的全部工具。顺序即 bind_tools 时模型看到的顺序：
# 高频的「记一笔、查账」放前面，红冲/确认这类低频放后面。
BILL_TOOLS = (
    bill_create,
    bill_list,
    bill_stats,
    bill_update,
    bill_reverse,
    bill_delete,
    bill_get,
    bill_pending_create,
    bill_pending_list,
    bill_pending_update,
    bill_pending_confirm,
    bill_pending_cancel,
    bill_cashflow,
    bill_subscription_create,
    bill_subscription_list,
    bill_subscription_scan,
    bill_subscription_update,
    bill_subscription_cancel,
    bill_subscription_renew,
    bill_subscription_get,
    bill_subscription_delete,
)

__all__ = [
    "READONLY_TOOL_NAMES",
    "BILL_TOOLS",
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
]
