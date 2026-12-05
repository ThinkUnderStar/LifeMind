"""
健康插件：身体状况与情绪日记的查询。

record.py 只负责「记」，这个模块负责「看」。没有它，用户问「我最近体重怎么样」
「上周睡得好吗」「这几天的情绪」时模型只能答「看不到历史」——而健康页明明
有整张记录列表和情绪日历。

数据来源分两张表：
- health_record：有数值的身体指标，用户手填和聊天里静默记的都在这；
- emotion_diary：定时任务按当天对话生成的日记，一天一条，带 mood/intensity。

两个工具都是只读，登记在包级 READONLY_TOOL_NAMES。
"""
import logging
import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.client.base import ServiceError
from app.client.health_client import health_service

from .common import NO_IDENTITY, _identity
from .record import METRIC_ALIASES

logger = logging.getLogger(__name__)

# 一次最多回多少条：工具结果直接进模型上下文，30 条足够看趋势，再多只是烧 token
MAX_ROWS = 30

# 用户说「最近」但没给范围时的默认窗口
DEFAULT_DAYS = 30

_DATE_RE = re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})")

MOOD_TEXT = {
    "happy": "开心", "calm": "平静", "neutral": "一般", "tired": "疲惫",
    "sad": "低落", "anxious": "焦虑", "angry": "烦躁", "down": "低落",
}


def _date(value: Optional[str]) -> Optional[str]:
    """
    把 2026/12/5、2026.12.05 收敛成 ISO；认不出来返回 None。

    刻意不在这里推算「上周」「最近三天」：模型手里有当前时间，换算成绝对日期
    是它的活；工具偷偷猜一个区间，用户看到的答案和问题就对不上了。
    """
    if not value:
        return None
    matched = _DATE_RE.search(str(value).strip())
    if not matched:
        return None
    year, month, day = matched.groups()
    try:
        return date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return None


def _metric_key(value: Optional[str]) -> Optional[str]:
    """指标名归一：中文别名转机器名，与 record.py 的写入口径保持一致。"""
    if not value:
        return None
    key = str(value).strip().lower()
    return METRIC_ALIASES.get(key, key)


def _fmt_record(item: Dict[str, Any]) -> str:
    """一条身体状况记录 → 一行人话。"""
    name = item.get("metricName") or item.get("metric") or "指标"
    unit = item.get("unit") or ""
    value = item.get("value") or "?"
    parts = [f"{item.get('recordDate') or '?'} {name} {value}{(' ' + unit) if unit else ''}"]
    if item.get("note"):
        parts.append(f"（{item['note']}）")
    # 来源不必每条都说，但用户问「这条哪来的」时要有据可查
    if item.get("source") == "agent" and item.get("sourceQuote"):
        parts.append(f"来源：他说「{item['sourceQuote']}」")
    return " ".join(parts)


def _fmt_emotion(item: Dict[str, Any]) -> str:
    """一条情绪日记 → 一行人话：日期、情绪、强度、标题。"""
    mood = MOOD_TEXT.get(item.get("mood"), item.get("mood") or "未标注")
    intensity = item.get("intensity")
    parts = [f"{item.get('recordDate') or '?'} 情绪：{mood}"]
    if intensity is not None:
        parts.append(f"强度 {intensity}/10")
    if item.get("title"):
        parts.append(f"「{item['title']}」")
    tags = item.get("tags") or []
    if tags:
        parts.append("标签：" + "、".join(str(t) for t in tags))
    return " ".join(parts)


def _page_lines(page: Dict[str, Any], formatter, empty: str) -> str:
    """分页结果 → 头部一行 + 每条一行；显式写 total 防止模型把本页当全部。"""
    records: List[Dict[str, Any]] = (page or {}).get("records") or []
    if not records:
        return empty
    total = (page or {}).get("total")
    lines = [f"共 {total} 条，本页 {len(records)} 条："]
    lines.extend(f"- {formatter(item)}" for item in records)
    return "\n".join(lines)


@tool(name_or_callable="health_list_records")
async def health_list_records(
        config: RunnableConfig,
        metric: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
) -> str:
    """
    查身体状况记录：体重、血压、心率、血糖、睡眠、步数这些有数值的指标。

    什么时候该用：用户问「我最近体重怎么样」「上周血压多少」「这个月睡了几小时」
    「我记的那些身体数据」。他问的是历史，就直接查，别说看不到。

    回答时给具体数字和变化（比如「这周 70、69.5，比上周轻了 0.5」），
    别只念一遍列表，也不要编没有的数据。

    :param config: 运行时上下文，由框架注入
    :param metric: 只看某个指标：weight / blood_pressure / heart_rate /
                   sleep / blood_sugar / step，也认中文「体重」「血压」；不传看全部
    :param start_date: 起始日期 YYYY-MM-DD；不传默认近 30 天
    :param end_date: 结束日期 YYYY-MM-DD；不传默认今天
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    today = date.today()
    params: Dict[str, Any] = {
        "size": MAX_ROWS,
        "endDate": _date(end_date) or today.isoformat(),
        "startDate": _date(start_date) or (today - timedelta(days=DEFAULT_DAYS)).isoformat(),
    }
    key = _metric_key(metric)
    if key:
        params["metric"] = key

    try:
        page = await health_service.list_records(identity, params)
    except ServiceError as e:
        return f"没查到：{e.message}"

    return _page_lines(
        page,
        _fmt_record,
        f"{params['startDate']} 到 {params['endDate']} 之间没有身体状况记录。",
    )


@tool(name_or_callable="health_list_emotions")
async def health_list_emotions(
        config: RunnableConfig,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
) -> str:
    """
    查情绪日记：系统每天根据对话生成的一条情绪小结（心情、强度、标题、标签）。

    什么时候该用：用户问「我这几天的情绪怎么样」「上周是不是一直很低落」
    「我这个月心情有变化吗」。

    注意：这是每天一条的日记，不是逐句聊天记录；某天没有日记就是没有，
    不要拿别的数据凑。说的时候讲趋势和变化，不要逐条念。

    :param config: 运行时上下文，由框架注入
    :param start_date: 起始日期 YYYY-MM-DD；不传默认近 30 天
    :param end_date: 结束日期 YYYY-MM-DD；不传默认今天
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    today = date.today()
    params: Dict[str, Any] = {
        "size": MAX_ROWS,
        "endDate": _date(end_date) or today.isoformat(),
        "startDate": _date(start_date) or (today - timedelta(days=DEFAULT_DAYS)).isoformat(),
    }

    try:
        page = await health_service.list_emotions(identity, params)
    except ServiceError as e:
        return f"没查到：{e.message}"

    return _page_lines(
        page,
        _fmt_emotion,
        f"{params['startDate']} 到 {params['endDate']} 之间没有情绪日记。",
    )
