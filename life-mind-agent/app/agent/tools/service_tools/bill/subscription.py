"""
账单插件：订阅哨兵的工具。

订阅 = 「每隔一段时间自动扣一次」的固定支出：视频会员、云盘、房租、话费套餐。
它和账单的区别不是「还没付」，而是「会反复发生」——所以单独一张表，
到扣款日由后台任务生成一笔**待确认**账，不自动记进正式账本。

工具名统一「bill_subscription_动作」；只读的 list / get / scan
登记在包级 READONLY_TOOL_NAMES。cancel / renew / delete 都算写操作，走确认卡。

为什么不给 settle：`POST /subscription/settle` 是后台定时任务调用的批量结算，
一次会把该用户所有到期订阅转成待确认账。让模型随手触发等于绕过「到点才结算」，
用户只是问一句「我的订阅呢」就可能凭空多出一批待确认账。
"""
import logging
import re
from datetime import date, timedelta
from typing import Any, Dict, Literal, Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.client.base import ServiceError
from app.client.bill_client import bill_service

from .common import (
    MAX_PAGE_SIZE,
    NO_IDENTITY,
    _amount,
    _fmt_page,
    _fmt_subscription,
    _fmt_subscription_scan,
    _identity,
    resolve_plain_date,
)

logger = logging.getLogger(__name__)

# 没给下次扣款日时按周期往后推的天数。刻意不用 resolve_bill_date：
# 那个优先吃用户原话，「我昨天开了个会员，每月 25 号扣」里的「昨天」会变成扣款日，
# 系统当天就会生成一笔待确认账。订阅的扣款日永远朝前看。
_CYCLE_DAYS: Dict[str, int] = {
    "weekly": 7,
    "monthly": 30,
    "quarterly": 91,
    "yearly": 365,
}

# 下游 @Pattern 只认这四个值；模型可能给「每月」「月付」这类中文，先归一
_CYCLE_ALIASES: Dict[str, str] = {
    "weekly": "weekly", "week": "weekly", "周": "weekly", "每周": "weekly", "周付": "weekly",
    "monthly": "monthly", "month": "monthly", "月": "monthly", "每月": "monthly", "月付": "monthly",
    "quarterly": "quarterly", "quarter": "quarterly", "季": "quarterly",
    "每季": "quarterly", "季度": "quarterly", "季付": "quarterly",
    "yearly": "yearly", "year": "yearly", "annual": "yearly", "年": "yearly",
    "每年": "yearly", "年付": "yearly", "包年": "yearly",
}

_NAME_MAX_CHARS = 100
_CATEGORY_MAX_CHARS = 50
_NOTE_MAX_CHARS = 500


def _cycle(value: Any) -> Optional[str]:
    """周期归一：只认下游枚举，认不出来返回 None，让模型改而不是猜一个周期。"""
    if value is None:
        return None
    text = str(value).strip().lower()
    return _CYCLE_ALIASES.get(text)


# 「每月 25 号」「下个月 5 日」这类原话：账单那边的口径是「相对日期把原话传给工具」，
# 模型很可能照做，所以这里自己认一下每月几号，别指望它一定转成 ISO。
_DAY_OF_MONTH = re.compile(r"(\d{1,2})\s*[号日]")


def _next_charge(value: Optional[str], cycle: str) -> str:
    """
    算出下次扣款日。

    优先级：显式日期 > 原话里的「几号」 > 按周期从今天往后推。
    绝不回落到今天：今天扣款会让后台立刻生成一笔待确认账，等于凭空扣一次钱。
    """
    explicit = resolve_plain_date(value)
    if explicit:
        return explicit

    matched = _DAY_OF_MONTH.search(str(value or ""))
    if matched:
        day = int(matched.group(1))
        if 1 <= day <= 31:
            today = date.today()
            # 本月 → 下月，取第一个不早于今天的；2 月没有 30 号时 try 会跳过
            for offset in (0, 1):
                year = today.year + (today.month - 1 + offset) // 12
                month = (today.month - 1 + offset) % 12 + 1
                try:
                    candidate = date(year, month, day)
                except ValueError:
                    continue
                if candidate >= today:
                    return candidate.isoformat()

    return (date.today() + timedelta(days=_CYCLE_DAYS[cycle])).isoformat()


@tool(name_or_callable="bill_subscription_create")
async def bill_subscription_create(
        config: RunnableConfig,
        name: str,
        amount: float,
        cycle: Literal["weekly", "monthly", "quarterly", "yearly"],
        next_charge_date: Optional[str] = None,
        trial_end_date: Optional[str] = None,
        category: Optional[str] = None,
        note: Optional[str] = None,
) -> str:
    """
    记一笔周期订阅：会反复自动扣钱的固定支出。

    什么时候该用：用户说「我开了个视频会员，每月 25 号扣 25」「云盘年费 298，明年 3 月到期」
    「房租每月 1 号 1800」「话费套餐每月 99」——凡是有固定周期、会再扣一次的，
    记成订阅，不要记成一次性账单（那只会让下次扣款又得说一遍）。

    【必填三项】名称、每期金额、周期。下次扣款日不知道就按今天往后推一个周期填，
    别为了一个日期卡住用户。

    【和 bill_create / bill_pending_create 的区别】
    - 已经扣了、只发生这一次 → bill_create；
    - 知道会扣但还没扣、且只此一次 → bill_pending_create；
    - 以后每隔一段时间都会扣 → 用本工具。

    到扣款日系统会生成一笔「待确认」账，不会自动记进正式账本，用户确认后才入账。

    :param config: 运行时上下文，由框架注入
    :param name: 订阅名，如「视频会员」「云盘年费」
    :param amount: 每期金额，正数
    :param cycle: 周期 weekly-每周 monthly-每月 quarterly-每季 yearly-每年
    :param next_charge_date: 下次扣款日，可传「下个月 25 号」这类说法；不传默认今天+1 周期
    :param trial_end_date: 试用到期日，只有用户提到「先试用」才填
    :param category: 分类，如「娱乐」「工具」「住房」
    :param note: 备注
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    clean_name = (name or "").strip()
    if not clean_name:
        return "没记成：订阅名不能为空。"
    amount_value = _amount(amount)
    if amount_value is None:
        return "没记成：每期金额得是正数，我没看懂你给的金额。"
    cycle_value = _cycle(cycle)
    if cycle_value is None:
        return "没记成：周期只能是每周(weekly)、每月(monthly)、每季(quarterly)或每年(yearly)。"

    body: Dict[str, Any] = {
        "name": clean_name[:_NAME_MAX_CHARS],
        "amount": amount_value,
        "cycle": cycle_value,
        # 没给日期就按周期从今天往后推：下游要求 nextChargeDate 必填，
        # 填今天会让系统立刻生成一笔待确认账，等于凭空扣一次钱
        "nextChargeDate": _next_charge(next_charge_date, cycle_value),
    }
    if trial_end_date:
        trial = resolve_plain_date(trial_end_date)
        if trial:
            body["trialEndDate"] = trial
    if category and category.strip():
        body["category"] = category.strip()[:_CATEGORY_MAX_CHARS]
    if note and note.strip():
        body["note"] = note.strip()[:_NOTE_MAX_CHARS]

    try:
        item = await bill_service.create_subscription(identity, body)
    except ServiceError as e:
        return f"没记成：{e.message}"

    logger.info(
        "agent 新建订阅：user_id=%s subscription_id=%s cycle=%s",
        identity.user_id, (item or {}).get("id"), cycle_value,
    )
    return f"已记下订阅，{_fmt_subscription(item)}"


@tool(name_or_callable="bill_subscription_update")
async def bill_subscription_update(
        config: RunnableConfig,
        subscription_id: int,
        name: Optional[str] = None,
        amount: Optional[float] = None,
        cycle: Optional[str] = None,
        next_charge_date: Optional[str] = None,
        trial_end_date: Optional[str] = None,
        category: Optional[str] = None,
        note: Optional[str] = None,
) -> str:
    """
    改一笔订阅，只传要改的字段。

    什么时候该用：用户说「会员涨到 30 了」「扣款日改成 5 号」「那个年费其实是一季度 74」
    「备注里写清是哪个账号」。字段留空表示不改，不是清空。

    注意：想停掉扣款别用这个工具，用 bill_subscription_cancel。

    :param config: 运行时上下文，由框架注入
    :param subscription_id: 订阅ID
    :param name: 新名称
    :param amount: 新每期金额，正数
    :param cycle: 新周期 weekly/monthly/quarterly/yearly
    :param next_charge_date: 新下次扣款日
    :param trial_end_date: 新试用到期日
    :param category: 新分类
    :param note: 新备注
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    body: Dict[str, Any] = {"id": int(subscription_id)}

    if name is not None:
        clean = name.strip()
        if not clean:
            return "没改成：订阅名不能为空。"
        body["name"] = clean[:_NAME_MAX_CHARS]
    if amount is not None:
        value = _amount(amount)
        if value is None:
            return "没改成：每期金额得是正数，我没看懂你给的金额。"
        body["amount"] = value
    if cycle is not None:
        value = _cycle(cycle)
        if value is None:
            return "没改成：周期只能是 weekly/monthly/quarterly/yearly。"
        body["cycle"] = value
    if next_charge_date is not None:
        parsed = resolve_plain_date(next_charge_date)
        if parsed is None:
            return "没改成：下次扣款日的日期我没看懂，请给 2026-12-25 这种格式。"
        body["nextChargeDate"] = parsed
    if trial_end_date is not None:
        parsed = resolve_plain_date(trial_end_date)
        if parsed is None:
            return "没改成：试用到期日的日期我没看懂，请给 2026-12-25 这种格式。"
        body["trialEndDate"] = parsed
    if category is not None:
        body["category"] = category.strip()[:_CATEGORY_MAX_CHARS]
    if note is not None:
        body["note"] = note.strip()[:_NOTE_MAX_CHARS]

    if len(body) == 1:
        return "没改成：你没有说要改什么。"

    try:
        item = await bill_service.update_subscription(identity, body)
    except ServiceError as e:
        return f"没改成：{e.message}"

    logger.info("agent 修改订阅：user_id=%s subscription_id=%s", identity.user_id, subscription_id)
    return f"已修改，{_fmt_subscription(item)}"


@tool(name_or_callable="bill_subscription_cancel")
async def bill_subscription_cancel(config: RunnableConfig, subscription_id: int) -> str:
    """
    取消一笔订阅：不再扣款，但记录留着（以后还能查到）。

    什么时候该用：用户说「那个会员我不续了」「把订阅停掉」「退订了」。
    和删除的区别：取消只是停止扣款并保留历史，用户说「别记了、删掉」才用删除。

    :param config: 运行时上下文，由框架注入
    :param subscription_id: 订阅ID
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY
    try:
        item = await bill_service.cancel_subscription(identity, int(subscription_id))
    except ServiceError as e:
        return f"没取消成：{e.message}"
    logger.info("agent 取消订阅：user_id=%s subscription_id=%s", identity.user_id, subscription_id)
    return f"已取消，{_fmt_subscription(item)}"


@tool(name_or_callable="bill_subscription_renew")
async def bill_subscription_renew(config: RunnableConfig, subscription_id: int) -> str:
    """
    跳过本期：这次不扣，把下次扣款日往后推一个周期，不生成任何账。

    什么时候该用：用户说「这个月我不用了，跳过」「这期先不扣，下个月再说」。
    它不会取消订阅，只是把这一个周期挪过去。

    :param config: 运行时上下文，由框架注入
    :param subscription_id: 订阅ID
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY
    try:
        item = await bill_service.renew_subscription(identity, int(subscription_id))
    except ServiceError as e:
        return f"没跳过：{e.message}"
    logger.info("agent 跳过订阅本期：user_id=%s subscription_id=%s", identity.user_id, subscription_id)
    return f"已跳过本期，{_fmt_subscription(item)}"


@tool(name_or_callable="bill_subscription_list")
async def bill_subscription_list(
        config: RunnableConfig,
        status: Optional[Literal["active", "cancelled", "expired"]] = None,
        page_num: int = 1,
) -> str:
    """
    查订阅清单：有哪些周期扣款、每期多少钱、下次什么时候扣。

    什么时候该用：用户问「我订了哪些会员」「每个月固定支出有哪些」
    「房租什么时候扣」。想知道「每月订阅一共多少钱」用 bill_subscription_scan，
    那个会给出折算后的月度总额。

    :param config: 运行时上下文，由框架注入
    :param status: active-生效中 cancelled-已取消 expired-已过期；不传看全部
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
        page = await bill_service.list_subscriptions(identity, params)
    except ServiceError as e:
        return f"没查到：{e.message}"
    return _fmt_page(page, _fmt_subscription)


@tool(name_or_callable="bill_subscription_get")
async def bill_subscription_get(config: RunnableConfig, subscription_id: int) -> str:
    """
    查一笔订阅的详情：金额、周期、下次扣款日、试用到期日、备注。

    什么时候该用：用户说「那个云盘订阅具体什么情况」「第 3 个订阅下次啥时候扣」。

    :param config: 运行时上下文，由框架注入
    :param subscription_id: 订阅ID
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY
    try:
        item = await bill_service.get_subscription(identity, int(subscription_id))
    except ServiceError as e:
        return f"没查到：{e.message}"
    return _fmt_subscription(item)


@tool(name_or_callable="bill_subscription_delete")
async def bill_subscription_delete(config: RunnableConfig, subscription_id: int) -> str:
    """
    删除一笔订阅记录（软删，彻底从清单里消失）。

    什么时候该用：用户明确说「这个订阅删掉」「别在清单里留着了」。
    只是不想再扣款的话用 bill_subscription_cancel——取消会保留记录，
    删除之后连历史都看不到了。用户没明确说删，就先按取消处理并问一句。

    :param config: 运行时上下文，由框架注入
    :param subscription_id: 订阅ID
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY
    try:
        await bill_service.delete_subscription(identity, int(subscription_id))
    except ServiceError as e:
        return f"没删成：{e.message}"
    logger.info("agent 删除订阅：user_id=%s subscription_id=%s", identity.user_id, subscription_id)
    return f"已删除订阅 id={int(subscription_id)}。"


@tool(name_or_callable="bill_subscription_scan")
async def bill_subscription_scan(config: RunnableConfig) -> str:
    """
    订阅哨兵：看哪些订阅试用快到期、哪些马上要扣款，以及每月订阅合计多少钱。

    什么时候该用：用户问「有没有快到期的订阅」「这个月固定要扣多少」
    「我订阅一个月总共花多少」。月度总额是按周期折算的（每周×4.33、每季÷3、每年÷12），
    跟用户说的时候带上「约」，别当成精确数字。

    :param config: 运行时上下文，由框架注入
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY
    try:
        result = await bill_service.scan_subscriptions(identity)
    except ServiceError as e:
        return f"没扫出来：{e.message}"
    return _fmt_subscription_scan(result)
