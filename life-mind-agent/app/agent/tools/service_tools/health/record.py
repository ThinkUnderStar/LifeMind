"""
健康插件：身体状况记录。

聊天里出现**具体数值**的身体指标（体重 70kg、血压 120/80、睡了 6 小时），
静默落一条到 health_record。用户不用再回健康面板手填——前端那张详情卡读的就是这张表，
所以「随口说一句」和「填一行表单」看到的是同一份数据。

链路：本工具 → health `/internal/record` → health_record 表。
不走 MQ、不弹窗、不进聊天流：记录本身不该打断对话。

与 care.py 的分工：care 是「主动打断用户」，这个工具是「悄悄记账」。
"""
import logging
import re
from datetime import date
from typing import Any, Dict, Optional, Tuple

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.client.base import ServiceError
from app.client.health_client import health_service

from .common import NO_IDENTITY, _identity

logger = logging.getLogger(__name__)

# 数据来源标记。health 侧留空时会去读 UserContext.currentClient()，
# 但内部调用没有网关身份头，那个值是空的——必须显式写死，否则落成 null。
SOURCE = "agent"

# 预置指标：模型只给 metric 时，展示名与单位从这里补齐，省掉两个必填参数。
# 不在表里的指标也允许（前端手填本就支持自定义），此时展示名退回 metric 原文。
#
# symptom 是「状况」这一档：腿疼、头痛、拉肚子、嗓子发干这类没有数值的身体不适。
# value 是文本（表里本来就是 varchar，注释写明「数值或文本」），unit 留空。
METRIC_PRESETS: Dict[str, Tuple[str, str]] = {
    "weight": ("体重", "kg"),
    "blood_pressure": ("血压", "mmHg"),
    "heart_rate": ("心率", "次/分"),
    "sleep": ("睡眠", "小时"),
    "blood_sugar": ("血糖", "mmol/L"),
    "step": ("步数", "步"),
    "symptom": ("状况", ""),
}

# 模型有时会直接给中文指标名。归一到同一个机器名，否则「体重」和 weight
# 会变成两个指标，前端按 metric 分组时各占一行。
METRIC_ALIASES: Dict[str, str] = {
    "体重": "weight",
    "血压": "blood_pressure",
    "心率": "heart_rate",
    "睡眠": "sleep",
    "血糖": "blood_sugar",
    "步数": "step",
    "状况": "symptom",
    "症状": "symptom",
    "不适": "symptom",
    "身体不适": "symptom",
}

# 模型可能把 2026/12/5、2026.12.05 原样塞进来。这里只收敛格式，
# 不做「昨天」这类相对推算——那是模型该在 record_date 里直接给出的 ISO 日期。
_DATE_RE = re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})")

VALUE_MAX_CHARS = 64
QUOTE_MAX_CHARS = 200
NOTE_MAX_CHARS = 200


def _normalize_metric(raw: str) -> str:
    """指标名归一：去空白、转小写、中文别名转机器名。"""
    key = (raw or "").strip().lower()
    return METRIC_ALIASES.get(key, key)


def _normalize_date(raw: str) -> str:
    """
    把各种日期写法收敛成 YYYY-MM-DD。

    认不出来就返回空串，让请求体不带 recordDate、由服务端按今天算——
    猜错日期比不猜更糟，会把数据挂到错误的一天上。
    """
    matched = _DATE_RE.search((raw or "").strip())
    if not matched:
        return ""
    year, month, day = matched.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


@tool(name_or_callable="health_save_record")
async def health_save_record(
        config: RunnableConfig,
        metric: str,
        value: str,
        unit: Optional[str] = None,
        record_date: Optional[str] = None,
        source_quote: Optional[str] = None,
        note: Optional[str] = None,
) -> str:
    """
    用户在聊天里提到身体状况时，静默记到健康记录里。两种情况都记：

    【一、有数值的指标】体重、血压、心率、血糖、睡眠时长、步数。
    「我今天称了 70 公斤」「血压 120 到 80」「昨晚睡了六个小时」「今天走了一万步」。
    这类用 metric=weight / blood_pressure / heart_rate / sleep / blood_sugar / step，
    value 只填数字。

    【二、没有数值的具体状况】腿疼、头痛、胃疼、嗓子发干、拉肚子、发烧、过敏、
    浑身没劲、失眠、头晕、腰扭了——只要说得具体就记一条 metric=symptom：
    value 填状况本身（「腿疼」），部位、时长、诱因这些细节写进 note
    （「右膝，走路时明显，两天了」）。「我腿疼」「今天头一直晕」「拉了一天肚子」
    都要记。这一档是健康记录的主要来源，不要因为没有数字就跳过。

    【不要记】
    - 泛泛到没有信息量的：「有点累」「还行」「不太舒服」——说了等于没说，记下来是空行；
    - 病史和用药：「我有高血压」「在吃降压药」——这是背景，不是一次发作；
    - 别人的数据：「我妈血压有点高」。
    这些只在回复里接住，不要调用本工具。

    记完不要在回复里汇报「已记录」——用户不需要知道后台动作，接着聊他说的内容。
    只有他明确问「记下来了吗」才答一句。
    同一个指标同一天说了好几次，只记一次（取最先说的那个）。

    :param config: 运行时上下文，由框架注入
    :param metric: 指标机器名。有数值的用 weight / blood_pressure / heart_rate /
                   sleep / blood_sugar / step；没有数值的状况一律用 symptom
    :param value: 指标值，统一用字符串。有数值的填数字（「70」「120/80」「6」）；
                   状况填状况本身（「腿疼」「头晕恶心」「拉肚子」）
    :param unit: 单位，预置指标可留空（会自动补 kg / mmHg 等）；状况不用填
    :param record_date: 归属日期 YYYY-MM-DD，默认今天；用户说「昨天量的」才填
    :param source_quote: 用户原话片段，便于日后回看这条数据是怎么来的
    :param note: 补充说明。数值指标写「饭后测的」「早起空腹」；
                 状况写部位、持续多久、什么情况下加重，如「右膝，走路时明显，两天了」
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    metric_key = _normalize_metric(metric)
    clean_value = str(value or "").strip()
    if not metric_key or not clean_value:
        return "没记下来：指标名和数值都不能为空。"

    preset_name, preset_unit = METRIC_PRESETS.get(metric_key, (None, None))
    metric_name = preset_name or (metric or "").strip() or metric_key
    final_unit = (unit or "").strip() or preset_unit or ""

    body: Dict[str, Any] = {
        "userId": identity.user_id,
        "metric": metric_key,
        "metricName": metric_name,
        "value": clean_value[:VALUE_MAX_CHARS],
        "source": SOURCE,
    }
    if final_unit:
        body["unit"] = final_unit
    if record_date:
        normalized = _normalize_date(record_date)
        if normalized:
            body["recordDate"] = normalized
    if source_quote:
        body["sourceQuote"] = source_quote.strip()[:QUOTE_MAX_CHARS]
    if note:
        body["note"] = note.strip()[:NOTE_MAX_CHARS]

    try:
        saved = await health_service.save_record(body)
    except ServiceError as e:
        # 原样回填：模型需要区分「服务没起」和「参数被拒」，而不是笼统说一句失败
        logger.warning(
            "健康记录写入失败：user_id=%s metric=%s reason=%s",
            identity.user_id, metric_key, e.message,
        )
        return f"没记下来：{e.message}"

    day = (saved or {}).get("recordDate") or body.get("recordDate") or date.today().isoformat()
    logger.info(
        "健康记录已写入：user_id=%s date=%s metric=%s value=%s",
        identity.user_id, day, metric_key, clean_value,
    )
    suffix = f" {final_unit}" if final_unit else ""
    return f"已记下 {day} 的{metric_name} {clean_value}{suffix}"
