"""
健康服务（life-mind-health，8006）的调用封装。

两组接口，鉴权方式不同，必须分开：

1. `/internal/**`：不吃网关注入的身份头，改用共享密钥 `X-Internal-Token`，
   所以 userId 由请求体显式给出（见 InternalController 的类注释）。写入与关怀走这组。
2. `/record/**`、`/emotion/**`：和日程/账单一样读三个身份头，
   agent 直连时自己带上（`build_headers`），按用户归属查数据。查询走这组。

**不能**把查询塞进 `_call`：那条路径固定带内部密钥、不带身份头，
打到 `/record/page` 会因为缺 `LifeMind-User-Id` 被 401 挡掉。

本模块不做业务判断（不决定该不该提醒、不判级别），只负责把请求发出去；
判断在工具层/调用方，文案也在那边组装。
"""
from typing import Any, Dict, Optional

from app.client.base import Identity, ServiceError, request_json
from app.core.settings import settings

SERVICE_NAME = "健康服务"

# 与 health 服务 InternalTokenFilter 的 TOKEN_HEADER 常量一致，改名要两边同时改
TOKEN_HEADER = "X-Internal-Token"


class HealthService:
    """
    健康服务的门面。所有方法都走内部密钥，不携带用户身份头。
    """

    @property
    def base_url(self) -> str:
        # 每次读 settings 而不是构造时缓存：Nacos 热更新后能立刻用上新地址
        return settings.HEALTH_SERVICE_URL

    async def _call(self, method: str, path: str, **kwargs: Any) -> Any:
        token = (settings.INTERNAL_API_TOKEN or "").strip()
        if not token:
            # fail-closed：health 侧的过滤器在密钥为空时一律 401，
            # 这里提前拦下并给一句能直接展示的话，避免把 401 当成「服务挂了」
            raise ServiceError(
                f"{SERVICE_NAME}未配置内部密钥（INTERNAL_API_TOKEN），这次操作没有发出去",
                service_name=SERVICE_NAME,
            )

        return await request_json(
            service_name=SERVICE_NAME,
            base_url=self.base_url,
            method=method,
            path=path,
            # 内部接口没有网关身份头，身份在请求体里
            identity=None,
            extra_headers={TOKEN_HEADER: token},
            **kwargs,
        )

    async def notify(self, body: Dict[str, Any]) -> None:
        """
        投递一条需要弹窗的健康提醒。

        下游只返回 Result<Void>，成功时 data 为 None；真正的落库与弹窗由
        MQ → message 服务的 NotificationConsumer 完成，本方法不等那条链路。

        :param body: HealthNotifyRequest 的驼峰字段：userId / title / content /
                     bizType / bizId / level / idempotentKey
        """
        await self._call("POST", "/internal/notify", body=body)

    async def save_record(self, body: Dict[str, Any]) -> Dict[str, Any]:
        """
        静默写入一条身体状况记录。

        与 notify 的区别：这个接口有返回体（刚写入的那条，含 id 与 recordDate），
        工具层用它向模型回报「记到了哪一天」，所以不能像 notify 那样丢弃返回值。

        :param body: HealthRecordCreateRequest 的驼峰字段：userId / recordDate /
                     metric / metricName / value / unit / sourceQuote / note / source
        :return: 落库后的记录，date 由服务端补（留空即今天）
        """
        return await self._call("POST", "/internal/record", body=body)

    # ==================== 用户维度的查询（身份头鉴权） ====================

    async def _call_as_user(
            self,
            identity: Identity,
            method: str,
            path: str,
            params: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """带身份头调用户维度接口。与 `_call` 相反：没有内部密钥，身份在请求头里。"""
        return await request_json(
            service_name=SERVICE_NAME,
            base_url=self.base_url,
            method=method,
            path=path,
            identity=identity,
            params=params,
        )

    async def list_records(
            self,
            identity: Identity,
            params: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        分页查身体状况记录。

        :param params: metric / startDate / endDate / size，None 值会被剔除
        :return: {records, total, size, current, pages}
        """
        return await self._call_as_user(identity, "GET", "/record/page", params)

    async def list_emotions(
            self,
            identity: Identity,
            params: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        分页查情绪日记（由定时任务生成，不是聊天的逐句记录）。

        :param params: startDate / endDate / size
        :return: {records, total, size, current, pages}
        """
        return await self._call_as_user(identity, "GET", "/emotion/page", params)


# 进程内单例：本身无状态（地址每次从 settings 读），工具层直接引用即可
health_service = HealthService()
