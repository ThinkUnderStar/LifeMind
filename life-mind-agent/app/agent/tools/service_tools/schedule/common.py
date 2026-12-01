"""
日程工具的内部实现：身份解析、时间与文案格式化、请求体组装。

工具方法在 items / batch / series / memo 四个模块里，这里只放它们共用的部分。
这些都是包内实现细节，不对外导出——包的公开接口见 `__init__.py`。
"""
import logging
import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from langchain_core.runnables import RunnableConfig

from app.client.base import Identity, ServiceError
from app.client.schedule_client import schedule_service

logger = logging.getLogger(__name__)

# 下游的状态/类型/优先级取值，格式化结果时用
STATUS_TEXT = {0: "未完成", 1: "已完成", 2: "已取消"}
TYPE_TEXT = {"schedule": "日程", "todo": "待办"}
PRIORITY_TEXT = {0: "低", 1: "中", 2: "高"}

# 重复规则的展示用词：频率的单位 + 星期几的中文
FREQ_UNIT_TEXT = {"DAILY": "天", "WEEKLY": "周", "MONTHLY": "月"}
DAY_TEXT = {"MO": "周一", "TU": "周二", "WE": "周三", "TH": "周四",
            "FR": "周五", "SA": "周六", "SU": "周日"}

# 一次最多返回多少条：服务端上限 100，这里压到 50——
# 工具结果是直接进模型上下文的，100 条格式化后能吃掉近万 token
MAX_PAGE_SIZE = 50

# 取不到身份时的统一回复：身份只认运行时 config，绝不做「默认用户」兜底
NO_IDENTITY = "未取到当前用户身份，这条操作没有执行。"



def _identity(config: RunnableConfig) -> Optional[Identity]:
    """
    从运行时 config 取用户身份三元组（ID + 角色 + 范围）。

    与内置工具同一口径：只认 `configurable.user_id`（网关校验 JWT 后注入），
    缺失就放弃这次调用，绝不回退到某个默认用户——那会往别人的数据里写东西。
    这里不做 int 转换失败的重试，格式不对说明上游写错了，记日志即可。

    roles/scopes 与 user_id 同源，都是网关校验 JWT 后注入的原始头，
    由 chat 层放进 configurable。它们决定 agent 调下游时能做什么，
    因此不能写死——写死等于 agent 用一个固定权限的账号代所有人操作。
    """
    configurable = config.get("configurable", {})
    raw = configurable.get("user_id")
    if raw is None or raw == "":
        logger.error("服务工具缺少 user_id，已跳过：configurable=%s", configurable)
        return None
    try:
        return Identity.of(
            raw,
            roles=configurable.get("user_roles"),
            scopes=configurable.get("user_scopes"),
        )
    except (TypeError, ValueError):
        logger.error("服务工具的 user_id 不是整数：%r", raw)
        return None



def _time_range(item: Dict[str, Any]) -> str:
    """
    把一条事项的时间压成一段可读文本，日程看起止、待办看截止。
    """
    if item.get("itemType") == "schedule":
        start = item.get("startTime") or ""
        end = item.get("endTime")
        return f"{start}~{end}" if end else start
    due = item.get("dueTime")
    return f"截止 {due}" if due else "无截止时间"



def _fmt_item(item: Dict[str, Any]) -> str:
    """
    单条事项 → 一行文本。

    故意不返回 JSON：模型对 JSON 里几十个字段（含 createTime/updateTime/source）
    没有分辨力，反而容易把 requestId 之类的内部字段写进回复里。只留用户关心的。
    """
    if not item:
        return "（空）"

    parts = [
        f"id={item.get('id')}",
        f"[{TYPE_TEXT.get(item.get('itemType'), item.get('itemType'))}]",
        item.get("title") or "(无标题)",
        _time_range(item),
    ]
    if item.get("location"):
        parts.append(f"@{item.get('location')}")
    if item.get("priority") is not None:
        parts.append(f"优先级{PRIORITY_TEXT.get(item.get('priority'), item.get('priority'))}")
    status = item.get("status")
    parts.append(STATUS_TEXT.get(status, f"状态{status}") if status is not None else "状态未知")

    offsets = item.get("remindOffsets")
    if offsets:
        parts.append("提醒：" + "、".join(f"提前{int(o)}分钟" if int(o) > 0 else "准时" for o in offsets))

    line = " ".join(str(p) for p in parts)
    if item.get("content"):
        line += f"\n    内容：{item.get('content')}"
    return line



async def _detail_after_write(identity: Identity, item_id: int) -> str:
    """
    写操作成功后回查一次详情。

    complete / cancel 接口返回的是 `Result<Void>`——下游只报「改成功了」，不带改后的样子。
    模型需要当前状态才能如实回话（「已标记完成，状态：已完成」），所以补一次读。
    回查失败不影响结论：写已经成功了，只是这句描述不够具体。
    """
    try:
        item = await schedule_service.get_item(identity, item_id)
    except ServiceError:
        logger.warning("写操作后回查事项失败：user_id=%s item_id=%s", identity.user_id, item_id)
        return f"id={item_id}（操作已执行，但当前状态查询失败）"
    return _fmt_item(item)



def _fmt_page(page: Dict[str, Any]) -> str:
    """
    分页结果 → 头部一行 + 每条一行。

    显式写出 total：模型经常把「这一页 20 条」当成「一共 20 条」，
    进而对用户说「你有 20 个待办」，实际有 80 个。
    """
    records = (page or {}).get("records") or []
    total = (page or {}).get("total")
    if not records:
        return "没有找到符合条件的事项。"

    lines = [f"共 {total} 条，本页 {len(records)} 条："]
    lines.extend(f"- {_fmt_item(item)}" for item in records)
    return "\n".join(lines)



def _fmt_memo(memo: Dict[str, Any]) -> str:
    """单条备忘录 → 一行文本。"""
    if not memo:
        return "（空）"
    title = memo.get("title") or "(无标题)"
    line = f"id={memo.get('id')} [备忘录] {title}"
    if memo.get("pinned") == 1:
        line += " 置顶"
    if memo.get("tags"):
        line += f" 标签={memo.get('tags')}"
    line += f"\n    内容：{memo.get('content')}"
    return line



def _fmt_series(series: Dict[str, Any]) -> str:
    """
    单条重复计划 → 一行文本。

    规则部分要说人话：「每 2 周的 周一、周三」比 FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE
    更容易被模型转述成用户听得懂的一句话。
    """
    if not series:
        return "（空）"

    freq = series.get("freq")
    unit = FREQ_UNIT_TEXT.get(freq, freq or "?")
    interval = series.get("interval") or 1
    rule = f"每{unit}" if interval == 1 else f"每{interval}{unit}"

    days = series.get("byDay") or []
    if days:
        rule += "的 " + "、".join(DAY_TEXT.get(d, d) for d in days)

    parts = [
        f"id={series.get('id')}",
        f"[{TYPE_TEXT.get(series.get('itemType'), series.get('itemType'))}]",
        series.get("title") or "(无标题)",
        rule,
        f"锚点 {series.get('baseTime')}",
    ]
    if series.get("durationMinutes"):
        parts.append(f"每次{series.get('durationMinutes')}分钟")
    if series.get("untilDate"):
        parts.append(f"至 {series.get('untilDate')}")
    if series.get("countLimit"):
        parts.append(f"共 {series.get('countLimit')} 次")
    if series.get("itemCount") is not None:
        parts.append(f"已展开 {series.get('itemCount')} 条")
    if series.get("firstItemId"):
        parts.append(f"首次 id={series.get('firstItemId')}")
    if series.get("lastItemId"):
        parts.append(f"末次 id={series.get('lastItemId')}")
    if series.get("status") == 1:
        parts.append("已结束")

    offsets = series.get("remindOffsets")
    if offsets:
        parts.append("提醒：" + "、".join(
            f"提前{int(o)}分钟" if int(o) > 0 else "准时" for o in offsets))

    line = " ".join(str(p) for p in parts)
    if series.get("content"):
        line += f"\n    内容：{series.get('content')}"
    return line



def _fmt_batch(result: Dict[str, Any], action: str) -> str:
    """
    批量操作结果 → 可读文本。

    逐条回报是服务端的设计（一条失败不回滚已成功的），这里必须把失败原因带上，
    否则模型只能对用户说「部分失败」，等于没说。
    """
    succeeded = (result or {}).get("succeeded") or []
    failed = (result or {}).get("failed") or []

    lines = [f"{action}：成功 {len(succeeded)} 条" + (f"（id={','.join(str(i) for i in succeeded)}）" if succeeded else "")]
    if failed:
        lines.append("失败 " + str(len(failed)) + " 条：")
        lines.extend(f"- id={f.get('id')}：{f.get('reason')}" for f in failed)
    return "\n".join(lines)



def _build_item_body(
        *,
        item_type: Optional[str] = None,
        title: Optional[str] = None,
        content: Optional[str] = None,
        location: Optional[str] = None,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        due_time: Optional[str] = None,
        priority: Optional[int] = None,
        remind_offsets: Optional[List[int]] = None,
) -> Dict[str, Any]:
    """
    组装下游请求体：只放有值的字段。

    None 必须被剔除而不是发 null：下游是「null = 不改」的部分更新语义，
    发 null 等于什么都没做；而创建时发 null 又会被当成显式空值。
    两边语义不同，统一「没值就不发」最省心。
    """
    mapping = {
        "itemType": item_type,
        "title": title,
        "content": content,
        "location": location,
        "startTime": start_time,
        "endTime": end_time,
        "dueTime": due_time,
        "priority": priority,
        "remindOffsets": remind_offsets,
    }
    return {k: v for k, v in mapping.items() if v is not None}


# ============================== 参数补全 ======================================

# 中文数词只认 single 字符与「半」：「提前二十天」这类组合数词不认，
# 抽不准就不抽，留给模型自己补——宁可漏补，也不要把「二十天」读成 2 天。
_CN_NUM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
           "六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "半": 0.5}

# 覆盖「提前半小时」「提前 30 分钟」「提前一个钟头」「提前两天」这些常见说法
_REMIND_PATTERN = re.compile(
    r"提前\s*([0-9]+|[一二两三四五六七八九十半])\s*个?\s*(分钟|分|小时|钟头|天|日)"
)

# 单位换算成分钟
_UNIT_MINUTES = {"分钟": 1, "分": 1, "小时": 60, "钟头": 60, "天": 1440, "日": 1440}

# 下游约束：一条事项最多 10 个提醒、最远提前 7 天
_REMIND_MAX_OFFSETS = 10
_REMIND_MAX_MINUTES = 10080


def parse_remind_offsets(text: str) -> List[int]:
    """从自然语言里抽「提前多久提醒」，返回分钟列表；抽不到返回空列表。

    为什么需要：执行模型经常只填核心参数，把「提前半小时提醒」落在参数外面，
    回复里答应了「14:30 提醒你」、库里一条提醒都没有。这里拿任务目标兜一层。

    覆盖：提前半小时 / 提前 30 分钟 / 提前一小时 / 提前一个钟头 / 提前两天。

    :param text: 任务目标或用户原话
    :return: 去重排序后的分钟列表，例如 [30]；没提到就 []
    """
    if not text:
        return []

    offsets = set()
    for value, unit in _REMIND_PATTERN.findall(text):
        number = int(value) if value.isdigit() else _CN_NUM.get(value)
        if number is None:
            continue
        minutes = int(round(number * _UNIT_MINUTES[unit]))
        if 0 <= minutes <= _REMIND_MAX_MINUTES:
            offsets.add(minutes)

    return sorted(offsets)[:_REMIND_MAX_OFFSETS]


def _current_task_goal(config: RunnableConfig) -> str:
    """取本轮正在执行的任务目标，由 run_tool 从 State 塞进 config。

    编排层只负责把上下文递下来（它不知道日程插件存在），怎么用由插件自己决定。
    取不到时返回空串，调用方按「没有上下文」处理即可。
    """
    configurable = (config or {}).get("configurable") or {}
    goal = configurable.get("current_task_goal")
    return goal if isinstance(goal, str) else ""


def _current_user_input(config: RunnableConfig) -> str:
    """取用户这一轮的原话，由 run_tool 从 State 塞进 config。

    为什么不能只靠任务目标：planner 生成的是概括，「提前半小时提醒」这种约束会被
    揉成「把会议提醒记进日程」，原文丢了就解析不出提醒偏移。原话是权威口径。
    """
    configurable = (config or {}).get("configurable") or {}
    text = configurable.get("current_user_input")
    return text if isinstance(text, str) else ""


def resolve_remind_offsets(config: RunnableConfig, model_value: List[int]) -> List[int]:
    """定提醒偏移：用户原话 > 任务目标 > 模型自己填的值。

    模型在这个参数上不可靠：要么不填（答应「14:30 提醒你」库里却一条提醒没有），
    要么填个错的（用户说提前半小时，它填 0 表示准时）。两种情况都见过，
    所以只要能从未被改写的原话里解析出确定值，就以原话为准；
    解析不出来（用户压根没提提前量）才退回模型给的值，此时它填 0 是合理的。

    :param config: 工具运行时配置
    :param model_value: 模型本次填的值，可能为空
    :return: 要落库的分钟列表
    """
    for source in (_current_user_input(config), _current_task_goal(config)):
        parsed = parse_remind_offsets(source)
        if parsed:
            return parsed
    return model_value or []


# ============================== 日期校正 ======================================

# 只认这几种写法的相对日期。为什么不认「月底」「下个月 5 号」：规则越多越容易误判，
# 而真正高频的是「明天」「下周三」这两种，把这两类做对，剩下的交给模型。
_WEEKDAY_CN = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}

# 按字数从多到少排：「大后天」必须先于「后天」命中，否则会少算一天
_DAY_OFFSET_WORDS = (("大后天", 3), ("后天", 2), ("明天", 1), ("明日", 1),
                     ("今天", 0), ("今日", 0))

# 「下周三」「本周五」「星期三」；前面紧邻「每」的是重复规则（每周三开会），不是某个具体日期
_WEEKDAY_PATTERN = re.compile(r"(?<![每])(下下|下|本|这|上)?\s*(?:周|星期)\s*([一二三四五六日天])")

# 模型给的时间可能是 2026-11-29 15:00，也可能是 2026-11-29T15:00:00，只替换日期段
_DATE_PART = re.compile(r"\d{4}-\d{1,2}-\d{1,2}")


def parse_relative_date(text: str, now: datetime) -> Optional[date]:
    """从原话里解析出它指的是哪一天；解析不出来返回 None。

    为什么要自己算：8B 模型做不了日期加法。实测今天 11-29 说「明天下午三点开会」，
    连跑三次落库全是 11-29，goal 和 start_time 一起错。日期错了，提醒就一定错，
    所以这一步不能交给模型。

    :param text: 用户原话
    :param now: 当前时刻，用于计算基准日
    :return: 目标日期；口径不明（如只说「最近有空吗」）时返回 None，表示不改模型给的值
    """
    if not text:
        return None

    today = now.date()

    # 先认「明天/后天/今天」这类明确的偏移词：「明天下午三点」比任何星期几都直接
    for word, offset in _DAY_OFFSET_WORDS:
        if word in text:
            return today + timedelta(days=offset)

    match = _WEEKDAY_PATTERN.search(text)
    if not match:
        return None

    prefix, day_char = match.group(1), match.group(2)
    # 上周是已经过去的日子，多半是在说「上周那件事」，不改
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

    # 没前缀的「周三」：取最近的那个，今天就是周三则取今天
    return today + timedelta(days=(target_index - today.weekday()) % 7)


def _rebase_date(value: str, target: date) -> str:
    """只把日期段换掉，时间部分原样保留（模型对「几点」的判断通常是对的）。"""
    if not isinstance(value, str) or not target:
        return value
    match = _DATE_PART.search(value)
    if not match:
        return value
    return value[:match.start()] + target.isoformat() + value[match.end():]


def resolve_item_dates(
        config: RunnableConfig,
        start_time: Optional[str],
        end_time: Optional[str],
        due_time: Optional[str],
) -> tuple:
    """按用户原话校正事项日期，只换日期不动时刻。

    只校正、不创造：原话里没有明确的相对日期时，模型给的日期原样保留。
    end_time / due_time 仅在原本与 start_time 同一天时才跟着改——
    否则「今晚 23:00 到明早 01:00」这种跨天安排会被压到同一天。

    :return: (start_time, end_time, due_time)
    """
    target = parse_relative_date(_current_user_input(config), datetime.now())
    if target is None:
        return start_time, end_time, due_time

    base_match = _DATE_PART.search(start_time or "")
    base_date = base_match.group(0) if base_match else None

    def follow(value: Optional[str]) -> Optional[str]:
        """start 没有日期（纯待办）时以它为准；有日期时只改同一天的那些。"""
        if isinstance(value, str) and value and (base_date is None or base_date in value):
            return _rebase_date(value, target)
        return value

    new_start = _rebase_date(start_time, target) if start_time else start_time
    return new_start, follow(end_time), follow(due_time)
