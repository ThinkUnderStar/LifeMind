"""
账单插件：正式账单的工具（记一笔、改、红冲、查、统计）。

工具名统一「bill_动作」；只读的那几个登记在包级 READONLY_TOOL_NAMES 里免确认，
其余默认敏感，执行前由 approval_gate 触发人工确认。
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
    _detail_after_write,
    _direction,
    _fmt_bill,
    _fmt_page,
    _fmt_stats,
    _identity,
    resolve_bill_date,
)

logger = logging.getLogger(__name__)


@tool(name_or_callable="bill_create")
async def bill_create(
        config: RunnableConfig,
        direction: Literal["expense", "income"],
        amount: float,
        bill_date: Optional[str] = None,
        purpose: Optional[str] = None,
        note: Optional[str] = None,
) -> str:
    """
    记一笔账：花出去的钱（expense）或收到的钱（income）。

    什么时候该用：用户说「晚饭花了 68」「工资到账 12000」「买了本书 39 块」
    「记一下这个月房租」——凡是涉及具体金额进出、以后要回看要统计的，都记一笔。

    【必填只有两样】方向和金额。用户没说用途、没说具体日期，就不要追问，
    直接记：用途可以不写，日期默认今天。别为了「用途是什么」反问用户。

    方向怎么选：花钱/付款/支出记 expense；收款/工资/报销到账记 income。
    注意「报销」这个词有歧义——「报销打车费 50」是支出（先垫付），
    「报销款到账 50」才是收入。分不清时按字面动作判断。

    日期怎么写：用户说「昨天」「前天」「明天」「周三」这类相对说法时，
    原样传进来即可，工具会按当前日期换算；给了绝对日期就用绝对日期
    （格式 YYYY-MM-DD）；都没说就不传，默认今天。不要自己算相对日期。

    :param config: 运行时上下文，由框架注入
    :param direction: expense-支出 income-收入
    :param amount: 金额，正数。用户说「花了 68」传 68，不要传 -68
    :param bill_date: 账单日期 YYYY-MM-DD；可传「昨天/周三」等相对说法；不传默认今天
    :param purpose: 用途，一句话，如「晚饭」「房租」。用户没说就不传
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
        "billDate": resolve_bill_date(config, bill_date),
    }
    if purpose and purpose.strip():
        body["purpose"] = purpose.strip()[:128]
    if note and note.strip():
        body["note"] = note.strip()[:512]

    try:
        item = await bill_service.create_bill(identity, body)
    except ServiceError as e:
        return f"没记成：{e.message}"

    bill_id = (item or {}).get("id")
    logger.info("agent 记账成功：user_id=%s bill_id=%s", identity.user_id, bill_id)
    if bill_id:
        return f"已记一笔，{await _detail_after_write(identity, bill_id)}"
    return f"已记一笔，{_fmt_bill(item)}"


@tool(name_or_callable="bill_update")
async def bill_update(
        config: RunnableConfig,
        bill_id: int,
        amount: Optional[float] = None,
        direction: Optional[str] = None,
        bill_date: Optional[str] = None,
        purpose: Optional[str] = None,
        note: Optional[str] = None,
) -> str:
    """
    改一条已有账单，只传要改的字段。

    什么时候该用：用户说「刚才那笔 68 记错了，是 86」「那顿饭改成请客」
    「房租那笔日期改成 1 号」。只改用途、补个备注也可以。

    【重要：金额有 1 天修改期】创建后次日 24:00 之前才能改金额、方向、日期；
    超过期限服务端会拒绝这三项的修改，但用途和备注随时都能补。
    用户隔了几天才来说金额错了，不要说「我改不了」就完了——
    应该说明金额已过修改期，问他要不要改成「红冲 + 重记」（见 bill_reverse 的说明），
    由他决定。不要跳过这一步自己替他红冲。

    字段留空表示不改，不是清空。

    :param config: 运行时上下文，由框架注入
    :param bill_id: 要改的账单ID
    :param amount: 新金额，正数
    :param direction: 新方向 expense/income
    :param bill_date: 新日期 YYYY-MM-DD，可传相对说法
    :param purpose: 新用途
    :param note: 新备注
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    body: Dict[str, Any] = {"id": int(bill_id)}

    if amount is not None:
        value = _amount(amount)
        if value is None:
            return "没改成：金额得是正数，我没看懂你给的金额。"
        body["amount"] = value
    if direction is not None:
        value = _direction(direction)
        if value is None:
            return "没改成：分不清是支出还是收入，expense 填支出、income 填收入。"
        body["direction"] = value
    if bill_date is not None:
        body["billDate"] = resolve_bill_date(config, bill_date)
    if purpose is not None:
        body["purpose"] = purpose.strip()[:128]
    if note is not None:
        body["note"] = note.strip()[:512]

    if len(body) == 1:
        return "没改成：你没有说要改什么。"

    try:
        item = await bill_service.update_bill(identity, body)
    except ServiceError as e:
        # 服务端对超期改金额会给出明确原因，原样回填让模型如实转述
        return f"没改成：{e.message}"

    logger.info("agent 改账成功：user_id=%s bill_id=%s", identity.user_id, bill_id)
    return f"已修改，{await _detail_after_write(identity, int(bill_id)) or _fmt_bill(item)}"


@tool(name_or_callable="bill_reverse")
async def bill_reverse(
        config: RunnableConfig,
        bill_id: int,
        correct_amount: float,
        reason: Optional[str] = None,
) -> str:
    """
    红冲一条记错的账单：保留原账，另记一笔反向账 + 一笔正确的账。

    什么时候该用：用户明确说「那笔金额错了，过了修改期，帮我纠正」
    「这笔是重复记的，冲掉」。金额已过 1 天修改期时，这是正规的纠正方式，
    不会把历史抹掉。

    【必须先问过用户】红冲会新增两条账，不是简单改一笔。用户没明确要纠正时
    不要自己调用——先按 bill_update 的说明告诉他金额已过修改期，
    问他要不要红冲，得到明确同意再调这个工具。

    :param config: 运行时上下文，由框架注入
    :param bill_id: 要红冲的原账单ID
    :param correct_amount: 正确金额，正数
    :param reason: 红冲原因，可选
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    value = _amount(correct_amount)
    if value is None:
        return "没冲成：正确金额得是正数，我没看懂你给的金额。"

    body: Dict[str, Any] = {"id": int(bill_id), "correctAmount": value}
    if reason and reason.strip():
        body["reason"] = reason.strip()[:512]

    try:
        result = await bill_service.reverse_bill(identity, body)
    except ServiceError as e:
        return f"没冲成：{e.message}"

    logger.info("agent 红冲成功：user_id=%s bill_id=%s", identity.user_id, bill_id)
    return f"已红冲并重建：{_fmt_bill(result) if isinstance(result, dict) else result}"


@tool(name_or_callable="bill_delete")
async def bill_delete(config: RunnableConfig, bill_id: int) -> str:
    """
    删掉一条刚记错的账（只能删 24 小时内新增的记录）。

    什么时候该用：用户说「刚才那笔记错了，删掉」「上一条别记了，去掉」
    「我没花这 68，删了它」——注意是**刚记错**，不是「这笔钱不该花」。

    只能删 24 小时内新增的账。超过 24 小时服务端会直接拒绝，
    那时不要反复重试，也不要骗用户说删掉了——如实告诉他过了删除期，
    纠正要走红冲（bill_reverse）。

    和红冲的区别：删除是真的把这条从账本里拿掉，只适合「本来就不该记」；
    如果账是真的、只是金额或方向错了，用红冲，历史要留痕。

    【必须先查过】调用前先用 bill_get 或 bill_list 确认是哪一条，
    别凭记忆猜 id：删错了钱就少一笔，用户很难发现。

    :param config: 运行时上下文，由框架注入
    :param bill_id: 要删的账单ID
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    try:
        await bill_service.delete_bill(identity, int(bill_id))
    except ServiceError as e:
        # 服务端的拒绝原因（超期、不是自己的账）原样转给模型，别自己编一套说辞
        return f"没删成：{e.message}"

    logger.info("agent 删除账单成功：user_id=%s bill_id=%s", identity.user_id, bill_id)

    # 回查一次：删掉之后应当查不到。查得到说明没生效，不能报成功
    try:
        await bill_service.get_bill(identity, int(bill_id))
    except ServiceError:
        return f"已删除账单 id={bill_id}，列表里不会再出现。"
    return f"删除请求已发出，但 id={bill_id} 仍能查到，可能没生效，请让用户在账本里确认一下。"


@tool(name_or_callable="bill_get")
async def bill_get(config: RunnableConfig, bill_id: int) -> str:
    """查一条账单的详情。用户说「那笔 68 的账」「 id 是 12 那笔」时用。"""
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY
    try:
        item = await bill_service.get_bill(identity, int(bill_id))
    except ServiceError as e:
        return f"没查到：{e.message}"
    return _fmt_bill(item)


@tool(name_or_callable="bill_list")
async def bill_list(
        config: RunnableConfig,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        direction: Optional[str] = None,
        page_num: int = 1,
) -> str:
    """
    查账：按日期段、收支方向翻账本。

    什么时候该用：用户说「这个月花了多少」「看看这几天的账」
    「把上个月的支出列出来」「我最近记了哪些账」。

    日期怎么写：用户说「这个月」「上周」这类相对说法时，换算成 YYYY-MM-DD
    再传（start_date 给月初/周一，end_date 给今天或月末）；给不出准确边界就
    两个都不传，查全部。日期工具会按当前日期换算相对说法，但「这个月」这种
    范围要先自己展开成起止两天。

    :param config: 运行时上下文，由框架注入
    :param start_date: 起始日期 YYYY-MM-DD，不传查全部
    :param end_date: 结束日期 YYYY-MM-DD，不传查到今天
    :param direction: expense 只看支出 / income 只看收入；不传看全部
    :param page_num: 页码，从 1 开始
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    params: Dict[str, Any] = {
        "pageNum": max(1, int(page_num)),
        "pageSize": MAX_PAGE_SIZE,
    }
    if start_date:
        params["startDate"] = resolve_bill_date(config, start_date)
    if end_date:
        params["endDate"] = resolve_bill_date(config, end_date)
    if direction is not None:
        value = _direction(direction)
        if value is None:
            return "没查成：分不清是支出还是收入，expense 填支出、income 填收入。"
        params["direction"] = value

    try:
        page = await bill_service.list_bills(identity, params)
    except ServiceError as e:
        return f"没查到：{e.message}"
    return _fmt_page(page, _fmt_bill)


@tool(name_or_callable="bill_stats")
async def bill_stats(
        config: RunnableConfig,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
) -> str:
    """
    统计一段时间的收支：总收入、总支出、结余、笔数。

    什么时候该用：用户问「这个月花多少」「收支情况怎么样」
    「本月结余多少」。注意查明细用 bill_list，这里只给汇总数字。

    日期同上：「这个月」要展开成月初到今天的 YYYY-MM-DD；给不出准确边界
    就不传，统计全部。

    :param config: 运行时上下文，由框架注入
    :param start_date: 起始日期 YYYY-MM-DD
    :param end_date: 结束日期 YYYY-MM-DD
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    params: Dict[str, Any] = {}
    if start_date:
        params["startDate"] = resolve_bill_date(config, start_date)
    if end_date:
        params["endDate"] = resolve_bill_date(config, end_date)

    try:
        stats = await bill_service.bill_statistics(identity, params)
    except ServiceError as e:
        return f"没统计出来：{e.message}"
    return _fmt_stats(stats)
