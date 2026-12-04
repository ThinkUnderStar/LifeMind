"""
健康工具的内部实现：身份解析。

与 `service_tools/schedule/common.py` 同一口径：只认运行时 config 里的
`user_id`（网关注入），缺失就放弃调用，绝不回退到某个默认用户——那会往
别人的账户里发通知。这里不共用那个模块，是为了让插件之间不互相 import：
删掉或改名一个插件的内部文件，不该影响另一个插件。
"""
import logging
from typing import Optional

from langchain_core.runnables import RunnableConfig

from app.client.base import Identity

logger = logging.getLogger(__name__)

# 取不到身份时的统一回复，与日程插件保持同一句话术
NO_IDENTITY = "未取到当前用户身份，这条操作没有执行。"


def _identity(config: RunnableConfig) -> Optional[Identity]:
    """
    从运行时 config 取用户身份三元组（ID + 角色 + 范围）。

    健康通知用的是内部密钥，下游不读这三个头；但身份仍然只从这里取，
    不新增第二套「当前用户」来源——userId 是这次投递的归属依据。
    """
    configurable = (config or {}).get("configurable") or {}
    raw = configurable.get("user_id")
    if raw is None or raw == "":
        logger.error("健康工具缺少 user_id，已跳过：configurable=%s", configurable)
        return None
    try:
        return Identity.of(
            raw,
            roles=configurable.get("user_roles"),
            scopes=configurable.get("user_scopes"),
        )
    except (TypeError, ValueError):
        logger.error("健康工具的 user_id 不是整数：%r", raw)
        return None
