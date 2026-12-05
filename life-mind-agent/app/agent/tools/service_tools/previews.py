"""
确认卡上的「到底要动哪一条」：按 id 回查几行人话。

## 为什么需要这个模块

敏感工具执行前要弹确认卡，卡片上原本只显示模型的入参。可写工具的入参往往
只有一个 id——「删除一条事项 / 条目 143」，用户根本不知道自己批准的是什么：
是明天下午的评审，还是三个月前那条已经办完的生日提醒？

这个模块补的就是这一段：拿 id 去服务里只读回查一次，翻译成标题、时间、金额
这类人能判断的信息，随 interrupt 载荷一起发给前端，卡片把它排在参数上面。

## 边界

- **只查不改**：这里只调 GET，不碰任何写接口。
- **失败就交白卷**：查不到、超时、服务挂了都返回空列表，卡片退回显示原始参数。
  摘要只是让人看得懂，绝不能因为它把确认流程卡死——用户点不了「同意」才是大问题。
- **不在这张卡上泄露多余内容**：只取判断所需的三五行，正文类长文本截断。
"""
import logging
from datetime import datetime
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from langchain_core.runnables import RunnableConfig

from app.client.base import Identity, ServiceError
from app.client.bill_client import bill_service
from app.client.schedule_client import schedule_service

logger = logging.getLogger(__name__)

# 一张卡上最多摆几行：再多用户就不看了，直接点同意
MAX_ROWS = 5
# 单个值最长多少字：标题类字段偶尔会很长，卡片放不下也读不完
MAX_VALUE_CHARS = 60

Details = List[Tuple[str, str]]


def _identity(config: RunnableConfig) -> Optional[Identity]:
    """从运行时 config 取身份三元组；缺失或格式错都返回 None。"""
    configurable = (config or {}).get("configurable") or {}
    raw = configurable.get("user_id")
    if raw is None or raw == "":
        return None
    try:
        return Identity.of(
            raw,
            roles=configurable.get("user_roles"),
            scopes=configurable.get("user_scopes"),
        )
    except (TypeError, ValueError):
        return None


def _as_int(raw: Any) -> Optional[int]:
    """模型偶尔把 id 写成 "#12" 或 "12"，转不动就当没有。"""
    if raw is None or isinstance(raw, bool):
        return None
    try:
        return int(str(raw).lstrip("#").strip())
    except (TypeError, ValueError):
        return None


def _clip(text: Any) -> str:
    value = "" if text is None else str(text)
    value = " ".join(value.split())
    return value if len(value) <= MAX_VALUE_CHARS else value[:MAX_VALUE_CHARS] + "…"


def _time_of(item: Dict[str, Any]) -> str:
    """日程看起止、待办看截止、备忘看更新时间——和列表里显示的口径保持一致。"""
    item_type = item.get("itemType")
    if item_type == "schedule":
        start = item.get("startTime") or ""
        end = item.get("endTime")
        return f"{start} ~ {end}" if end else start
    if item_type == "todo":
        due = item.get("dueTime")
        return f"截止 {due}" if due else "无截止时间"
    return ""


def _amount_text(value: Any) -> str:
    try:
        return f"¥{float(value):.2f}"
    except (TypeError, ValueError):
        return "¥?"


# ============================ 日程 ============================

async def _preview_schedule_item(
        config: RunnableConfig,
        tool_name: str,
        args: Dict[str, Any],
) -> Details:
    """一条事项要删/要改/要完成：把标题和时间摆出来，用户才知道点的是哪条。"""
    identity = _identity(config)
    item_id = _as_int(args.get("item_id"))
    if identity is None or item_id is None:
        return []

    try:
        item = await schedule_service.get_item(identity, item_id)
    except ServiceError:
        # 已经删掉了、或者不是这个人的——多半是用户点过一次同意，卡是旧的那张
        return [("事项", f"id={item_id}（已查不到，可能刚被删掉）")]
    if not item:
        return [("事项", f"id={item_id}（已查不到，可能刚被删掉）")]

    rows: Details = [
        ("事项", _clip(item.get("title") or "(无标题)")),
        ("时间", _clip(_time_of(item))),
    ]
    if item.get("location"):
        rows.append(("地点", _clip(item.get("location"))))
    # 删已经做完的事、删重复计划里的某一期，风险不一样，状态和来源要说清楚
    status = item.get("status")
    rows.append(("状态", {0: "未完成", 1: "已完成", 2: "已取消"}.get(status, f"状态{status}")))
    return rows[:MAX_ROWS]


async def _preview_schedule_batch(
        config: RunnableConfig,
        tool_name: str,
        args: Dict[str, Any],
) -> Details:
    """批量操作：先给条数，再逐条列前几条——用户核对的是「删的是不是这几件」。"""
    identity = _identity(config)
    raw_ids = args.get("item_ids") or []
    if identity is None or not isinstance(raw_ids, list) or not raw_ids:
        return []

    ids = [i for i in (_as_int(x) for x in raw_ids) if i is not None]
    if not ids:
        return []

    try:
        items = await schedule_service.get_items(identity, ids)
    except ServiceError:
        return [("共", f"{len(ids)} 条（明细暂时查不到）")]
    if not items:
        return [("共", f"{len(ids)} 条（都查不到，可能已删除）")]

    missing = len(ids) - len(items)
    rows: Details = [("共", f"{len(items)} 条" + (f"（另有 {missing} 条已不存在）" if missing > 0 else ""))]
    for index, item in enumerate(items[:MAX_ROWS - 1], start=1):
        label = f"{index}. {_clip(item.get('title') or '(无标题)')}"
        rows.append((label, _clip(_time_of(item))))
    if len(items) > MAX_ROWS - 1:
        rows.append(("…", f"还有 {len(items) - (MAX_ROWS - 1)} 条"))
    return rows[:MAX_ROWS]


async def _preview_schedule_memo(
        config: RunnableConfig,
        tool_name: str,
        args: Dict[str, Any],
) -> Details:
    """备忘：只有标题时用户分不清是哪张便签，把正文开头一并带上。"""
    identity = _identity(config)
    memo_id = _as_int(args.get("memo_id"))
    if identity is None or memo_id is None:
        return []

    try:
        memo = await schedule_service.get_memo(identity, memo_id)
    except ServiceError:
        return [("备忘", f"id={memo_id}（已查不到，可能刚被删掉）")]
    if not memo:
        return [("备忘", f"id={memo_id}（已查不到，可能刚被删掉）")]

    rows: Details = [("备忘", _clip(memo.get("title") or "(无标题)"))]
    if memo.get("content"):
        rows.append(("内容", _clip(memo.get("content"))))
    if memo.get("tags"):
        rows.append(("标签", _clip(memo.get("tags"))))
    return rows[:MAX_ROWS]


# ============================ 账单 ============================

async def _preview_bill(
        config: RunnableConfig,
        tool_name: str,
        args: Dict[str, Any],
) -> Details:
    """
    一笔账要删/要改/要红冲：金额、方向、日期、用途是判断依据。

    删除时额外标一句窗口状态：删除只放行 24 小时内新增的记录，
    用户在这张卡上就能看出「这条删得掉还是要走红冲」，不必等点完才被服务端拒。
    """
    identity = _identity(config)
    bill_id = _as_int(args.get("id") or args.get("bill_id"))
    if identity is None or bill_id is None:
        return []

    try:
        bill = await bill_service.get_bill(identity, bill_id)
    except ServiceError:
        return [("账单", f"id={bill_id}（已查不到，可能刚被删掉）")]
    if not bill:
        return [("账单", f"id={bill_id}（已查不到）")]

    direction = "支出" if bill.get("direction") == "expense" else "收入"
    rows: Details = [
        ("账单", f"{direction} {_amount_text(bill.get('amount'))}"),
        ("日期", _clip(bill.get("billDate"))),
    ]
    if bill.get("purpose"):
        rows.append(("用途", _clip(bill.get("purpose"))))
    if bill.get("note"):
        rows.append(("备注", _clip(bill.get("note"))))

    if tool_name == "bill_delete":
        created = bill.get("createTime")
        rows.append(("记账时间", _clip(created)))
        rows.append(("能否删除", "在 24 小时窗口内，可以删" if _within_delete_window(created)
                     else "已超过 24 小时，服务端会拒绝，只能走红冲"))
    return rows[:MAX_ROWS + 1]


def _within_delete_window(created: Any) -> bool:
    """
    与 BillServiceImpl.withinDeleteWindow 同一把尺子：创建后 24 小时内可删。

    这里只用于卡片上的提示文案；真正的拦截在服务端，这边判断错了也不影响安全。
    """
    if not created:
        return False

    text = str(created).replace("T", " ").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        width = 19 if fmt == "%Y-%m-%d %H:%M:%S" else (16 if fmt.endswith("%H:%M") else 10)
        try:
            moment = datetime.strptime(text[:width], fmt)
        except ValueError:
            continue
        return (datetime.now() - moment).total_seconds() < 24 * 3600
    return False


async def _preview_subscription(
        config: RunnableConfig,
        tool_name: str,
        args: Dict[str, Any],
) -> Details:
    """订阅：删/取消影响后面的现金流预演，把扣款日和金额说清楚。"""
    identity = _identity(config)
    sub_id = _as_int(args.get("subscription_id"))
    if identity is None or sub_id is None:
        return []

    try:
        sub = await bill_service.get_subscription(identity, sub_id)
    except ServiceError:
        return [("订阅", f"id={sub_id}（已查不到，可能刚被删掉）")]
    if not sub:
        return [("订阅", f"id={sub_id}（已查不到，可能刚被删掉）")]

    rows: Details = [
        ("订阅", _clip(sub.get("name") or "(未命名)")),
        ("金额", f"{_amount_text(sub.get('amount'))} / {_clip(sub.get('cycle') or '—')}"),
        ("下次扣款", _clip(sub.get("nextChargeDate"))),
    ]
    if sub.get("trialEndDate"):
        rows.append(("试用至", _clip(sub.get("trialEndDate"))))
    return rows[:MAX_ROWS]


# 工具 → 回查函数。没登记的（金额、标题这类参数本身就够懂的写操作）不预览。
TOOL_PREVIEWS: Dict[str, Callable[[RunnableConfig, str, Dict[str, Any]], Awaitable[Details]]] = {
    "schedule_update_item": _preview_schedule_item,
    "schedule_complete_item": _preview_schedule_item,
    "schedule_cancel_item": _preview_schedule_item,
    "schedule_delete_item": _preview_schedule_item,
    "schedule_batch_complete": _preview_schedule_batch,
    "schedule_batch_delete": _preview_schedule_batch,
    "schedule_memo_update": _preview_schedule_memo,
    "schedule_memo_delete": _preview_schedule_memo,
    "bill_update": _preview_bill,
    "bill_reverse": _preview_bill,
    "bill_delete": _preview_bill,
    "bill_subscription_update": _preview_subscription,
    "bill_subscription_cancel": _preview_subscription,
    "bill_subscription_delete": _preview_subscription,
}

__all__ = ["TOOL_PREVIEWS", "Details"]
