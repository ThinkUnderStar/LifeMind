"""
账单插件：待确认账单的工具。

待确认账单 = 「会有这笔钱进出，但还没真的付」。用户先声明，系统帮着盯，
到期确认后才转正成正式账单。pending 态可以随意改，1 天锁定窗口从转正那刻起算。

工具名统一「bill_pending_动作」；只读的 list 登记在包级 READONLY_TOOL_NAMES。
"""
import logging
from typing import Any, Dict, Literal, Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.client.base import ServiceError
from app.client.bill_client import bill_service

from .common import (
    MAX_PAGE_SIZE,
    NO_IDENTITY,
    _amount,
    _direction,
    _fmt_bill,
    _fmt_cashflow,
    _fmt_page,
    _fmt_pending,
    _identity,
    resolve_bill_date,
)

logger = logging.getLogger(__name__)


@tool(name_or_callable="bill_pending_create")
async def bill_pending_create(
        config: RunnableConfig,
        direction: Literal["expense", "income"],
        amount: float,
        expected_date: Optional[str] = None,
        purpose: Optional[str] = None,
        note: Optional[str] = None,
) -> str:
    """
    记一条「待确认」的账：知道会有这笔钱进出，但钱还没付、也还没到账。

    什么时候该用：用户说「月底要交 1800 房租，还没付」「下周有笔 500 报销要到账」
    「快递说退货 89 块会退回来，还没到」——凡是还没真实发生、但确定会发生的钱，
    先记待确认，不要直接记进正式账本。

    【和 bill_create 的区别】已经花出去/收到了才用 bill_create；
    还没付/没到账、只是预告一笔钱，用这个工具。用户说「还没付」是关键信号。

    【必填只有方向和金额】用途、日期没说就别追问：日期默认今天，用途可以不写。

    日期怎么写：用户说「月底」「下周」这类范围时，取一个具体日子
    （月底取当月最后一天，下周取下周一），工具也能换算「明天/周三」这类相对说法。

    :param config: 运行时上下文，由框架注入
    :param direction: expense-将支出 income-将收入
    :param amount: 金额，正数
    :param expected_date: 预计发生日期，可传相对说法；不传默认今天
    :param purpose: 用途，可选
    :param note: 补充说明，可选
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    direction_value = _direction(direction)
    if direction_value is None:
        return "没记成：分不清是支出还是收入，expense 填支出、income 填收入。"
    amount_value = _amount(amount)
    if amount_value is None:
        return "没记成：金额得是正数，我没看懂你给的金额。"

    body: Dict[str, Any] = {
        "direction": direction_value,
        "amount": amount_value,
        "expectedDate": resolve_bill_date(config, expected_date),
    }
    if purpose and purpose.strip():
        body["purpose"] = purpose.strip()[:128]
    if note and note.strip():
        body["note"] = note.strip()[:512]

    try:
        item = await bill_service.create_pending(identity, body)
    except ServiceError as e:
        return f"没记成：{e.message}"

    logger.info("agent 建待确认账单：user_id=%s pending_id=%s", identity.user_id, (item or {}).get("id"))
    return f"已记一条待确认账，{_fmt_pending(item)}"


@tool(name_or_callable="bill_pending_update")
async def bill_pending_update(
        config: RunnableConfig,
        pending_id: int,
        direction: Optional[str] = None,
        amount: Optional[float] = None,
        expected_date: Optional[str] = None,
        purpose: Optional[str] = None,
        note: Optional[str] = None,
) -> str:
    """
    改一条待确认账单，只传要改的字段。

    什么时候该用：用户说「房租那笔改成 1900」「退款日期推到下周」
    「那笔其实是支出不是收入」。待确认状态随便改，没有 1 天限制——
    钱都还没付，改是正常的。

    字段留空表示不改，不是清空。

    :param config: 运行时上下文，由框架注入
    :param pending_id: 待确认账单ID
    :param direction: 新方向 expense/income
    :param amount: 新金额，正数
    :param expected_date: 新预计日期
    :param purpose: 新用途
    :param note: 新备注
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    body: Dict[str, Any] = {"id": int(pending_id)}

    if direction is not None:
        value = _direction(direction)
        if value is None:
            return "没改成：分不清是支出还是收入，expense 填支出、income 填收入。"
        body["direction"] = value
    if amount is not None:
        value = _amount(amount)
        if value is None:
            return "没改成：金额得是正数，我没看懂你给的金额。"
        body["amount"] = value
    if expected_date is not None:
        body["expectedDate"] = resolve_bill_date(config, expected_date)
    if purpose is not None:
        body["purpose"] = purpose.strip()[:128]
    if note is not None:
        body["note"] = note.strip()[:512]

    if len(body) == 1:
        return "没改成：你没有说要改什么。"

    try:
        item = await bill_service.update_pending(identity, body)
    except ServiceError as e:
        return f"没改成：{e.message}"

    logger.info("agent 改待确认账单：user_id=%s pending_id=%s", identity.user_id, pending_id)
    return f"已修改，{_fmt_pending(item)}"


@tool(name_or_callable="bill_pending_confirm")
async def bill_pending_confirm(
        config: RunnableConfig,
        pending_id: int,
        actual_amount: Optional[float] = None,
        note: Optional[str] = None,
) -> str:
    """
    确认一笔待确认账：钱真的付了/到账了，转成正式账单。

    什么时候该用：用户说「房租 1800 已经交了」「那笔退款到了」
    「把待确认的都确认掉」。确认后会正式记一笔账，后续统计才计入。

    金额可能与预告不同（比如实际付了 1850），用 actual_amount 传真实金额；
    不传就按待确认时的金额转正。

    :param config: 运行时上下文，由框架注入
    :param pending_id: 待确认账单ID
    :param actual_amount: 实际金额，正数；不传按原金额
    :param note: 确认时补的备注，可选
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    body: Dict[str, Any] = {"id": int(pending_id)}
    if actual_amount is not None:
        value = _amount(actual_amount)
        if value is None:
            return "没确认成：实际金额得是正数，我没看懂你给的金额。"
        body["actualAmount"] = value
    if note and note.strip():
        body["note"] = note.strip()[:512]

    try:
        item = await bill_service.confirm_pending(identity, body)
    except ServiceError as e:
        return f"没确认成：{e.message}"

    logger.info("agent 转正待确认账单：user_id=%s pending_id=%s", identity.user_id, pending_id)
    # 下游回 {pending, bill}：bill 是转正后的正式账单，字段是 billDate，
    # 不能用 _fmt_pending 渲染（会把 expectedDate/status 显示成「?」）。
    # 兼容只回待确认记录的旧契约。
    payload = item if isinstance(item, dict) else {}
    bill = payload.get("bill")
    if bill:
        return f"已确认转正，{_fmt_bill(bill)}"
    pending = payload.get("pending") or item
    return f"已确认转正，{_fmt_pending(pending)}"


@tool(name_or_callable="bill_pending_cancel")
async def bill_pending_cancel(config: RunnableConfig, pending_id: int) -> str:
    """
    取消一条待确认账：这事不发生了，从现金流预演里拿掉。

    什么时候该用：用户说「房租那笔不用记了」「退款取消了」「那笔别等了」。
    取消不删除记录，只是状态改成已取消，以后还能查到。

    :param config: 运行时上下文，由框架注入
    :param pending_id: 待确认账单ID
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY
    try:
        item = await bill_service.cancel_pending(identity, int(pending_id))
    except ServiceError as e:
        return f"没取消成：{e.message}"
    logger.info("agent 取消待确认账单：user_id=%s pending_id=%s", identity.user_id, pending_id)
    return f"已取消，{_fmt_pending(item)}"


@tool(name_or_callable="bill_pending_list")
async def bill_pending_list(
        config: RunnableConfig,
        status: Optional[Literal["pending", "confirmed", "cancelled"]] = None,
        page_num: int = 1,
) -> str:
    """
    查待确认账单：看还有哪些钱等着付/到账。

    什么时候该用：用户说「有哪些待确认的账」「还没付的都有啥」
    「我记的那些预告到账的」。

    :param config: 运行时上下文，由框架注入
    :param status: pending-还没确认 confirmed-已转正 cancelled-已取消；不传看全部
    :param page_num: 页码，从 1 开始
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    params: Dict[str, Any] = {
        "pageNum": max(1, int(page_num)),
        "pageSize": MAX_PAGE_SIZE,
    }
    if status:
        params["status"] = status

    try:
        page = await bill_service.list_pending(identity, params)
    except ServiceError as e:
        return f"没查到：{e.message}"
    return _fmt_page(page, _fmt_pending)


@tool(name_or_callable="bill_cashflow")
async def bill_cashflow(config: RunnableConfig, days: int = 30) -> str:
    """
    现金流预演：看未来一段时间每天预计还剩多少钱，哪些日子可能不够。

    什么时候该用：用户问「这个月钱够花吗」「月底会不会超支」
    「看看接下来的余额」。它把已花的账、待确认要花的钱叠在一起算，
    不是单纯的余额查询。

    注意：这是预估，不是精确账单。跟用户说的时候用「预计」「可能」这类词，
    不要把预演数字说成确定的事实。

    :param config: 运行时上下文，由框架注入
    :param days: 看未来多少天，默认 30，最多 90
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    window = max(1, min(90, int(days)))
    try:
        result = await bill_service.cashflow_preview(identity, window)
    except ServiceError as e:
        return f"没算出预演：{e.message}"
    return _fmt_cashflow(result)
