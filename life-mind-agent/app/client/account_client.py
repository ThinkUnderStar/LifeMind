"""
账户服务（life-mind-account，8002）的调用封装。

目前只用一个接口：插件能力描述清单（`/user/internal/plugin-prompts`），
供 `context_build` 拼「可以调用的插件」板块。

## 为什么不带身份头

那份清单是**全局**的（上架 + 写了说明书的插件），与具体用户无关；
「这个用户启用了哪些」由网关注入的 `LifeMind-User-Plugins` 决定，在 agent 侧过滤。
不把这层过滤挪到下游，是因为启停数据本来就在请求上下文里，再查一次只会
多一个「两边不一致」的机会。

## 为什么单独成模块而不是塞进 base

`base` 是通用的 HTTP 基座（连接复用、身份头、统一解包），不认识任何具体服务；
每多一个下游服务就多一个门面，接口路径和字段口径的变动才不会串到别人身上。
"""
from typing import Any, Dict, List

from app.client.base import request_json
from app.core.settings import settings

SERVICE_NAME = "账户服务"


class AccountService:
    """
    账户服务的门面。成员方法都对应一个真实的 HTTP 接口。
    """

    @property
    def base_url(self) -> str:
        # 每次读 settings 而不是构造时缓存：Nacos 热更新后能立刻用上新地址
        return settings.ACCOUNT_SERVICE_URL

    async def fetch_plugin_prompts(self) -> List[Dict[str, Any]]:
        """
        取插件能力描述清单。

        :return: `[{pluginKey, name, summary, capabilities}]`；下游返回非列表时返回空列表
        :raises ServiceError: 连不通、超时或业务码非 200——由调用方决定怎么兜底
        """
        data = await request_json(
            service_name=SERVICE_NAME,
            base_url=self.base_url,
            method="GET",
            path="/user/internal/plugin-prompts",
            # 全局清单，与用户无关：不注入身份头，避免下游误以为这是代表某个用户查询
            identity=None,
        )
        if not isinstance(data, list):
            return []
        return [item for item in data if isinstance(item, dict)]


account_service = AccountService()
