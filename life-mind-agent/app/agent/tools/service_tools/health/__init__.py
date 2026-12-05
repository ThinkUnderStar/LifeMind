"""
健康插件的工具包（plugin_key = health）。

一个插件一个包，子包名 = 插件 key，工具名统一「health_动作」。
`service_catalog` 在导入时校验这个前缀，写错了启动即报错。

两个方向：

- 写：record 把聊天里提到的身体指标数值静默记下来（health_save_record）；
       care 给用户发一条关怀提醒（health_send_care_notice）；
- 读：records 查历史身体状况与情绪日记（health_list_records / health_list_emotions）。

写往 health 服务走 `/internal/**`（共享密钥，userId 在请求体里）；
读走 `/record/page`、`/emotion/page`（三个身份头，按用户归属查）。
两组的鉴权方式不同，所以 client 里分成两套调用，别混。

## 只读名单

只有两个查询工具登记为只读。record / care 都是写操作，不该被当成只读放行；
但它们也不走确认卡：健康/情绪这一路按产品口径一律直接调用，
由 `service_catalog.is_sensitive_tool` 里一条「health 插件的工具直接放行」统一处理，
不必在这里逐个登记工具名。

**正因为整组免确认，这里绝不加删除类工具**——那等于让模型不经同意就能抹掉健康数据。
"""
from typing import FrozenSet

from .care import health_send_care_notice
from .record import health_save_record
from .records import health_list_emotions, health_list_records

# 只读工具（免人工确认）：两个查询。写入/关怀不登记，见上面的说明。
READONLY_TOOL_NAMES: FrozenSet[str] = frozenset({
    "health_list_records",
    "health_list_emotions",
})

# 健康插件提供的全部工具。顺序即 bind_tools 时模型看到的顺序：
# 先记录、再查历史，最后才是关怀（主动打断，最低频）。
HEALTH_TOOLS = (
    health_save_record,
    health_list_records,
    health_list_emotions,
    health_send_care_notice,
)

__all__ = [
    "READONLY_TOOL_NAMES",
    "HEALTH_TOOLS",
    "health_save_record",
    "health_list_records",
    "health_list_emotions",
    "health_send_care_notice",
]
