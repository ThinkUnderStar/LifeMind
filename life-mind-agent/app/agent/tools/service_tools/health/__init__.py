"""
健康插件的工具包（plugin_key = health）。

一个插件一个包，子包名 = 插件 key，工具名统一「health_动作」。
`service_catalog` 在导入时校验这个前缀，写错了启动即报错。

现在只有一个工具：

- care：给用户发一条关怀提醒（health_send_care_notice）。

## 为什么不登记只读名单

这个工具会往通知表落一条记录并让前端弹窗，是写操作，所以不进只读名单。
但它也不走确认卡：健康/情绪这一路按产品口径一律直接调用，
由 `service_catalog.is_sensitive_tool` 里一条「health 插件的工具直接放行」统一处理，
不必在这里逐个登记工具名。
"""
from typing import FrozenSet

from .care import health_send_care_notice

# 只读工具（免人工确认）：当前没有。关怀提醒是写操作，见上面的说明。
READONLY_TOOL_NAMES: FrozenSet[str] = frozenset()

# 健康插件提供的全部工具。顺序即 bind_tools 时模型看到的顺序。
HEALTH_TOOLS = (
    health_send_care_notice,
)

__all__ = [
    "READONLY_TOOL_NAMES",
    "HEALTH_TOOLS",
    "health_send_care_notice",
]
