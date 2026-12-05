"""
账单工具的内部实现：身份解析、金额/方向归一化、日期校正、结果格式化。

与 schedule / health 同一口径：身份只认运行时 config 里的 user_id，
缺失就放弃调用，绝不回退到某个默认用户——那会往别人账本里写数据。

这个模块不对外导出，包的公开接口见 __init__.py；也不 import 别的插件子包，
删掉或改名一个插件不该影响另一个。
"""
import logging
import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, Optional

from langchain_core.runnables import RunnableConfig

from app.client.base import Identity, ServiceError
from app.client.bill_client import bill_service

logger = logging.getLogger(__name__)

# 取不到身份时的统一回复，与其余插件同一句话术
NO_IDENTITY = "未取到当前用户身份，这条操作没有执行。"

# 一次最多返回多少条：工具结果直接进模型上下文，压到 50 条避免吃掉几千 token
MAX_PAGE_SIZE = 50

DIRECTION_TEXT = {"expense": "支出", "income": "收入"}
STATUS_TEXT = {"pending": "待确认", "confirmed": "已转正", "cancelled": "已取消"}

# 订阅周期：模型只认 weekly/monthly/quarterly/yearly，回话要转成人话
CYCLE_TEXT = {"weekly": "每周", "monthly": "每月", "quarterly": "每季", "yearly": "每年"}
# 订阅状态：cancelled 是「已取消」、expired 是「已过期」，两者都不再扣款
SUB_STATUS_TEXT = {"active": "生效中", "cancelled": "已取消", "expired": "已过期"}
# 订阅告警类型
ALERT_TEXT = {"trial_ending": "试用将到期", "upcoming_charge": "即将扣款"}


def _identity(config: RunnableConfig) -> Optional[Identity]:
    """从运行时 config 取用户身份三元组，缺失/格式错都返回 None。"""
    configurable = (config or {}).get("configurable") or {}
    raw = configurable.get("user_id")
    if raw is None or raw == "":
        logger.error("账单工具缺少 user_id，已跳过：configurable=%s", configurable)
        return None
    try:
        return Identity.of(
            raw,
            roles=configurable.get("user_roles"),
            scopes=configurable.get("user_scopes"),
        )
    except (TypeError, ValueError):
        logger.error("账单工具的 user_id 不是整数：%r", raw)
        return None


def _amount(value: Any) -> Optional[float]:
    """
    金额归一：只接受能转成正数的数值，返回保留两位的小数。

    模型偶尔把金额写成「128.5 元」这种带单位的字符串，这里剥掉常见修饰；
    转不动返回 None，由调用方回一句「金额没看懂」——猜一个数记进账本比不记更糟。
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        text = value.strip().replace(",", "").replace("元", "").replace("￥", "").replace("¥", "")
        try:
            number = float(text)
        except (TypeError, ValueError):
            return None
    else:
        return None
    if number <= 0:
        return None
    return round(number, 2)


def _direction(value: Any) -> Optional[str]:
    """
    方向归一：出/支出/花钱 → expense；入/收入/进账 → income。
    模型给的值不在字典里就返回 None，不猜——记反方向比不记更糟。
    """
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ("expense", "out", "支出", "出账", "出", "花", "付"):
        return "expense"
    if text in ("income", "in", "收入", "进账", "入账", "入", "收", "到账", "进钱"):
        return "income"
    return None


# ============================== 日期校正 ======================================

_WEEKDAY_CN = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}

# 按字数从多到少：「大后天」必须先于「后天」命中
_DAY_OFFSET_WORDS = (
    ("大后天", 3), ("后天", 2), ("明天", 1), ("明日", 1),
    ("今天", 0), ("今日", 0), ("昨天", -1), ("昨日", -1), ("前天", -2),
)

_WEEKDAY_PATTERN = re.compile(
    r"(?<![每])(下下|下|本|这|上)?\s*(?:周|星期)\s*([一二三四五六日天])"
)
_DATE_PART = re.compile(r"\d{4}-\d{1,2}-\d{1,2}")


def _current_user_input(config: RunnableConfig) -> str:
    configurable = (config or {}).get("configurable") or {}
    text = configurable.get("current_user_input")
    return text if isinstance(text, str) else ""


def parse_relative_date(text: str, now: datetime) -> Optional[date]:
    """
    从用户原话里解析相对日期；解析不出来返回 None。

    8B 模型算不了「昨天=今天-1」，实测记账时容易把日期写成今天。
    高频说法（今天/昨天/前天/明天/周X）在这里自己算，剩下的交给模型。
    """
    if not text:
        return None
    today = now.date()

    for word, offset in _DAY_OFFSET_WORDS:
        if word in text:
            return today + timedelta(days=offset)

    match = _WEEKDAY_PATTERN.search(text)
    if not match:
        return None
    prefix, day_char = match.group(1), match.group(2)
    if prefix == "上":
        return None

    target_index = _WEEKDAY_CN[day_char]
    this_monday = today - timedelta(days=today.weekday())
    if prefix == "下下":
        return this_monday + timedelta(days=14 + target_index)
    if prefix == "下":
        return this_monday + timedelta(days=7 + target_index)
    if prefix in ("本", "这"):
        return this_monday + timedelta(days=target_index)
    return today + timedelta(days=(target_index - today.weekday()) % 7)


def resolve_bill_date(config: RunnableConfig, value: Optional[str]) -> str:
    """
    定账单日期：用户原话里的相对日期 > 模型给的值 > 今天。

    :return: YYYY-MM-DD
    """
    target = parse_relative_date(_current_user_input(config), datetime.now())
    if target is not None:
        return target.isoformat()

    if isinstance(value, str) and value.strip():
        text = value.strip().replace("/", "-").replace(".", "-")
        matched = _DATE_PART.search(text)
        if matched:
            year, month, day = matched.group(0).split("-")
            try:
                return date(int(year), int(month), int(day)).isoformat()
            except ValueError:
                pass

    return date.today().isoformat()


def resolve_plain_date(value: Optional[str]) -> Optional[str]:
    """
    只认显式日期，不读用户原话。

    账单日期（billDate）是「钱什么时候动的」，用户说「昨天」就该是昨天，
    所以那边用 `resolve_bill_date` 优先吃原话。但订阅的扣款日永远在未来：
    用户说「我昨天开了个会员，每月 25 号扣」，原话里的「昨天」绝不能变成
    下次扣款日——那等于让系统当天就去生成一笔待确认账。

    :return: YYYY-MM-DD；解析不出来返回 None，由调用方决定兜底或报错
    """
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("/", "-").replace(".", "-")
    matched = _DATE_PART.search(text)
    if not matched:
        return None
    year, month, day = matched.group(0).split("-")
    try:
        return date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return None


# ============================== 结果格式化 =====================================

def _fmt_bill(item: Dict[str, Any]) -> str:
    """单笔账单 → 一行人话，不给 JSON：模型对几十个字段没有分辨力。"""
    if not item:
        return "（空）"
    direction = DIRECTION_TEXT.get(item.get("direction"), item.get("direction") or "?")
    amount = item.get("amount")
    amount_text = f"¥{float(amount):.2f}" if amount is not None else "¥?"
    parts = [
        f"id={item.get('id')}",
        f"[{direction}]",
        amount_text,
        item.get("billDate") or "?",
    ]
    if item.get("purpose"):
        parts.append(item["purpose"])
    if item.get("note"):
        parts.append(f"备注：{item['note']}")
    if item.get("reversalOf"):
        parts.append(f"（红冲 id={item['reversalOf']}）")
    return " ".join(str(p) for p in parts)


def _fmt_pending(item: Dict[str, Any]) -> str:
    """单条待确认账单 → 一行人话。"""
    if not item:
        return "（空）"
    direction = DIRECTION_TEXT.get(item.get("direction"), item.get("direction") or "?")
    amount = item.get("amount")
    amount_text = f"¥{float(amount):.2f}" if amount is not None else "¥?"
    status = STATUS_TEXT.get(item.get("status"), item.get("status") or "?")
    parts = [
        f"id={item.get('id')}",
        f"[待确认 {direction}]",
        amount_text,
        f"预计 {item.get('expectedDate') or '?'}",
        status,
    ]
    if item.get("purpose"):
        parts.append(item["purpose"])
    if item.get("confirmedBillId"):
        parts.append(f"→ 正式账单 id={item['confirmedBillId']}")
    return " ".join(str(p) for p in parts)


def _fmt_subscription(item: Dict[str, Any]) -> str:
    """单笔订阅 → 一行人话：名称、每期金额、周期、下次扣款日、状态。"""
    if not item:
        return "（空）"
    amount = item.get("amount")
    amount_text = f"¥{float(amount):.2f}" if amount is not None else "¥?"
    cycle = CYCLE_TEXT.get(item.get("cycle"), item.get("cycle") or "?")
    status = SUB_STATUS_TEXT.get(item.get("status"), item.get("status") or "?")
    parts = [
        f"id={item.get('id')}",
        item.get("name") or "（未命名）",
        f"{cycle} {amount_text}",
        f"下次扣款 {item.get('nextChargeDate') or '?'}",
        status,
    ]
    # 试用期是用户最关心的一条信息，单独提出来，别混在备注里
    if item.get("trialEndDate"):
        parts.append(f"试用至 {item['trialEndDate']}")
    if item.get("category"):
        parts.append(f"分类：{item['category']}")
    if item.get("note"):
        parts.append(f"备注：{item['note']}")
    return " ".join(str(p) for p in parts)


def _fmt_subscription_scan(result: Dict[str, Any]) -> str:
    """哨兵扫描 → 月度合计 + 待关注项。没有待关注项也要明说，避免模型自行脑补。"""
    if not result:
        return "订阅扫描没有返回数据。"
    alerts = result.get("alerts") or []
    monthly = result.get("monthlyTotal")
    lines = []
    if monthly is not None:
        lines.append(f"当前生效订阅折算每月约 ¥{float(monthly):.2f}")
    if not alerts:
        lines.append("没有试用将到期或即将扣款的订阅。")
        return "\n".join(lines)
    lines.append(f"有 {len(alerts)} 条需要关注：")
    for item in alerts:
        kind = ALERT_TEXT.get(item.get("type"), item.get("type") or "待关注")
        amount = item.get("amount")
        amount_text = f"，涉及 ¥{float(amount):.2f}" if amount is not None else ""
        lines.append(
            f"- [{kind}] id={item.get('id')} {item.get('name') or '（未命名）'}"
            f"（{item.get('date') or '?'}{amount_text}）"
        )
    return "\n".join(lines)


def _fmt_page(page: Dict[str, Any], formatter) -> str:
    """分页结果 → 头部一行 + 每条一行；显式写 total 防止模型把本页当全部。"""
    records = (page or {}).get("records") or []
    total = (page or {}).get("total")
    if not records:
        return "没有找到符合条件的记录。"
    lines = [f"共 {total} 条，本页 {len(records)} 条："]
    lines.extend(f"- {formatter(item)}" for item in records)
    return "\n".join(lines)


def _fmt_stats(stats: Dict[str, Any]) -> str:
    """统计结果 → 几行金额汇总。"""
    if not stats:
        return "这段时间没有账目。"
    parts = []
    for key, label in (
        ("income", "收入"), ("expense", "支出"), ("balance", "结余"),
        ("count", "笔数"),
    ):
        if stats.get(key) is not None:
            value = stats[key]
            if key == "count":
                parts.append(f"{label} {value} 笔")
            else:
                parts.append(f"{label} ¥{float(value):.2f}")
    return "，".join(parts) if parts else str(stats)


def _fmt_cashflow(result: Dict[str, Any]) -> str:
    """现金流预演 → 余额不足的日子排前面，其余按日期列。"""
    if not result:
        return "现金流预演没有返回数据。"
    days = result.get("days") or []
    warnings = result.get("warnings") or []
    lines = []
    if warnings:
        lines.append("⚠ 以下日子可能余额不足：")
        for item in warnings:
            lines.append(f"- {item.get('date')}：预计余额 ¥{float(item.get('balance', 0)):.2f}")
        lines.append("")
    lines.append(f"未来 {len(days)} 天余额预演：")
    for item in days[:40]:
        lines.append(
            f"- {item.get('date')}：预计 ¥{float(item.get('balance', 0)):.2f}"
            + (f"（{item.get('note')}）" if item.get("note") else "")
        )
    if not days:
        lines.append("（暂无数据）")
    return "\n".join(lines)


async def _detail_after_write(identity: Identity, bill_id: int) -> str:
    """写操作成功后回查一次详情，模型才能如实回话。失败不影响结论。"""
    try:
        item = await bill_service.get_bill(identity, bill_id)
    except ServiceError:
        logger.warning("写操作后回查账单失败：user_id=%s bill_id=%s", identity.user_id, bill_id)
        return f"id={bill_id}（操作已执行，但当前状态查询失败）"
    return _fmt_bill(item)
