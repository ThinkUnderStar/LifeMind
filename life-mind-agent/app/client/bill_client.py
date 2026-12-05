"""
账单服务（life-mind-bill，8007）的调用封装。

与 schedule_client 同构：一个方法对应一个 HTTP 接口，参数名保持 Python 风格，
请求体里再转成下游的驼峰字段。身份三元组由工具层传进来，原样注入请求头，
本模块不做业务判断——1 天锁定窗口、红冲规则、转正规则都在服务端有权威实现。

## 接口契约（与下游 DDL 对齐，改路径要两边同时改）

- 账单：POST /bill/create、PUT /bill/update、POST /bill/reverse、
        GET /bill/{id}、GET /bill/page、GET /bill/statistics
- 待确认：POST /pending/create、PUT /pending/update、POST /pending/confirm、
          POST /pending/cancel、GET /pending/page
- 订阅：POST /subscription/create、PUT /subscription/update、
        POST /subscription/{id}/cancel、POST /subscription/{id}/renew、
        GET /subscription/{id}、GET /subscription/page、
        DELETE /subscription/{id}、GET /subscription/scan
- 现金流预演：GET /cashflow/preview

注意：这些接口目前下游还没实现（服务只有 /ping 自检口），工具写好后调用会 404。
契约先定在这里，补服务端时照这个实现即可。
"""
from typing import Any, Dict, Optional

from app.client.base import Identity, request_json
from app.core.settings import settings

SERVICE_NAME = "账单服务"


class BillService:
    """账单服务的门面。所有方法都要求传 Identity，下游据此做数据归属。"""

    @property
    def base_url(self) -> str:
        # 每次读 settings 而不是构造时缓存：Nacos 热更新后能立刻用上新地址
        return settings.BILL_SERVICE_URL

    async def _call(self, identity: Identity, method: str, path: str, **kwargs: Any) -> Any:
        return await request_json(
            service_name=SERVICE_NAME,
            base_url=self.base_url,
            method=method,
            path=path,
            identity=identity,
            **kwargs,
        )

    # ==================== 正式账单 ====================

    async def create_bill(self, identity: Identity, body: Dict[str, Any]) -> Dict[str, Any]:
        """记一笔。direction / amount 必填，billDate/purpose/note 可选。"""
        return await self._call(identity, "POST", "/bill/create", body=body)

    async def update_bill(self, identity: Identity, body: Dict[str, Any]) -> Dict[str, Any]:
        """
        改账单。只传要改的字段；服务端按「创建后次日 24:00 前」判锁定，
        超期改金额/方向/日期会被拒，改用途/备注仍放行。
        """
        return await self._call(identity, "PUT", "/bill/update", body=body)

    async def reverse_bill(self, identity: Identity, body: Dict[str, Any]) -> Dict[str, Any]:
        """红冲：记一笔反向账 + 一笔正确的账，两条都留审计轨迹。"""
        return await self._call(identity, "POST", "/bill/reverse", body=body)

    async def get_bill(self, identity: Identity, bill_id: int) -> Dict[str, Any]:
        """取单笔详情。"""
        return await self._call(identity, "GET", f"/bill/{int(bill_id)}")

    async def delete_bill(self, identity: Identity, bill_id: int) -> None:
        """
        删一笔（逻辑删除）。服务端只放行 24 小时内新增的记录，
        超期会抛 ServiceError（FORBIDDEN），消息里写清了原因。
        """
        await self._call(identity, "DELETE", f"/bill/{int(bill_id)}")

    async def list_bills(self, identity: Identity, params: Dict[str, Any]) -> Dict[str, Any]:
        """分页查账，返回 {records, total, pageNum, pageSize ...}。"""
        return await self._call(identity, "GET", "/bill/page", params=params)

    async def bill_statistics(
            self,
            identity: Identity,
            params: Dict[str, Any],
    ) -> Dict[str, Any]:
        """按日期段统计出账/入账/结余，供月度汇总。"""
        return await self._call(identity, "GET", "/bill/statistics", params=params)

    # ==================== 待确认账单 ====================

    async def create_pending(self, identity: Identity, body: Dict[str, Any]) -> Dict[str, Any]:
        """声明一笔「会有钱进出但还没付」的账。"""
        return await self._call(identity, "POST", "/pending/create", body=body)

    async def update_pending(self, identity: Identity, body: Dict[str, Any]) -> Dict[str, Any]:
        """改待确认账单。pending 态可随意改，不受 1 天锁定限制。"""
        return await self._call(identity, "PUT", "/pending/update", body=body)

    async def confirm_pending(self, identity: Identity, body: Dict[str, Any]) -> Dict[str, Any]:
        """确认转正：pending → confirmed，并落一条正式账单。"""
        return await self._call(identity, "POST", "/pending/confirm", body=body)

    async def cancel_pending(self, identity: Identity, pending_id: int) -> Dict[str, Any]:
        """取消待确认：pending → cancelled，从现金流预演中移除但不删记录。"""
        return await self._call(identity, "POST", "/pending/cancel", body={"id": int(pending_id)})

    async def list_pending(self, identity: Identity, params: Dict[str, Any]) -> Dict[str, Any]:
        """分页查待确认账单，可按 status 过滤。"""
        return await self._call(identity, "GET", "/pending/page", params=params)

    # ==================== 订阅哨兵 ====================

    async def create_subscription(self, identity: Identity, body: Dict[str, Any]) -> Dict[str, Any]:
        """新增一笔周期订阅。name/amount/cycle/nextChargeDate 必填。"""
        return await self._call(identity, "POST", "/subscription/create", body=body)

    async def update_subscription(self, identity: Identity, body: Dict[str, Any]) -> Dict[str, Any]:
        """改订阅。字段为 null 表示不改；status 可传 active/cancelled。"""
        return await self._call(identity, "PUT", "/subscription/update", body=body)

    async def cancel_subscription(self, identity: Identity, subscription_id: int) -> Dict[str, Any]:
        """取消订阅：status → cancelled，记录保留，不再参与扣款提醒。"""
        return await self._call(
            identity, "POST", f"/subscription/{int(subscription_id)}/cancel",
        )

    async def renew_subscription(self, identity: Identity, subscription_id: int) -> Dict[str, Any]:
        """跳过本期：只把下次扣款日往后推一个周期，不生成任何账。"""
        return await self._call(
            identity, "POST", f"/subscription/{int(subscription_id)}/renew",
        )

    async def get_subscription(self, identity: Identity, subscription_id: int) -> Dict[str, Any]:
        """取单笔订阅详情。"""
        return await self._call(identity, "GET", f"/subscription/{int(subscription_id)}")

    async def list_subscriptions(self, identity: Identity, params: Dict[str, Any]) -> Dict[str, Any]:
        """分页查订阅，可按 status（active/cancelled/expired）与 category 过滤。"""
        return await self._call(identity, "GET", "/subscription/page", params=params)

    async def delete_subscription(self, identity: Identity, subscription_id: int) -> None:
        """软删一条订阅。用户说「这个订阅别记了」才用；只是不想再扣款应该走 cancel。"""
        await self._call(identity, "DELETE", f"/subscription/{int(subscription_id)}")

    async def scan_subscriptions(self, identity: Identity) -> Dict[str, Any]:
        """
        哨兵扫描：试用将到期 / 即将扣款的订阅，以及 active 订阅折算的月度总额。

        返回 {alerts, trialEnding, upcomingCharge, monthlyTotal}，
        全部由用户自己填的日期直接推出来，不含任何推断。
        """
        return await self._call(identity, "GET", "/subscription/scan")

    # ==================== 现金流预演 ====================

    async def cashflow_preview(
            self,
            identity: Identity,
            days: int = 30,
    ) -> Dict[str, Any]:
        """未来 N 天每日预计余额：正式账 + pending 账叠出来的余额曲线。"""
        return await self._call(identity, "GET", "/cashflow/preview", params={"days": days})


# 进程内单例：本身无状态（地址每次从 settings 读），工具层直接引用即可
bill_service = BillService()
