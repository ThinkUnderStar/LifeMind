"""情绪日记生成（服务间内部接口，不走图、不流式、不落库）。

调用方是健康服务的定时任务：传 user_id + date，本模块从 agent 自己的 MySQL
取这一天该用户的 user 消息，调一次 chat LLM，把结构化结果同步返回。
健康服务拿到结果后写自己的 emotion_diary 表——agent 这边不存任何健康数据。

为什么查库放在 agent 而不是健康服务：消息表 life_mind_agent.chat_message 本来
就在 agent 库，让健康服务连过来查等于多一份跨库耦合；由持有数据的一方取，
调用方只传「谁的哪一天」，接口契约最小。

不走 LangGraph 图：这个接口只做一次确定性提炼，没有多轮、没有工具、没有确认，
套图只会平白多三次模型调用和一套 checkpoint。用 ChatLlmManager.get_chat_llm()
（不绑工具）+ ainvoke，判据全在 EMOTION_DIARY_SYSTEM_PROMPT 里。
"""
import json
import logging
import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy import select

from app.agent.prompts import EMOTION_DIARY_SYSTEM_PROMPT
from app.component_manager.agent_component import ChatLlmManager
from app.db.mysql.entities import ChatMessageEntity, ConversationEntity
from app.db.mysql.session import session_scope
from app.exception.exceptions import BusinessException
from app.schemas.web.request import EmotionDiaryGenerateDto
from app.schemas.web.response import EmotionDiaryDto
from app.schemas.web.result import Result

logger = logging.getLogger(__name__)

# 上限保护：一天的对话极少超过这个数，超了说明是异常数据或攻击；
# 截断时保留最新的——情绪判断看结尾的状态比看开头更准。
MAX_MESSAGES = 200
MAX_PROMPT_CHARS = 12000
MAX_SINGLE_MSG_CHARS = 2000

VALID_MOODS = ("开心", "平静", "焦虑", "低落", "生气", "疲惫")
MAX_INTENSITY = 3
MAX_SCORE = 5
MAX_TAGS = 4


def _parse_day(text: Optional[str]) -> date:
    """目标日期；不传默认昨天——定时任务通常在次日凌晨跑。"""
    if not text:
        return datetime.now().date() - timedelta(days=1)
    try:
        return date.fromisoformat(text.strip())
    except (TypeError, ValueError):
        raise BusinessException(message="date 必须是 YYYY-MM-DD", code=400)


async def _load_user_messages(user_id: int, day: date) -> List[str]:
    """查指定用户某一天（服务器本地自然日）的 user 消息正文，按时间正序。

    join conversation 是为了按 user_id 过滤——chat_message 表本身没有 user_id，
    归属唯一来源就是 conversation.user_id。deleted 两边都判，避免删掉的会话
    或被回溯撤销的消息继续参与情绪判断。
    """
    start = datetime.combine(day, datetime.min.time())
    end = start + timedelta(days=1)

    async with session_scope() as db:
        rows = (await db.execute(
            select(ChatMessageEntity.content)
            .join(
                ConversationEntity,
                ChatMessageEntity.conversation_id == ConversationEntity.id,
            )
            .where(
                ConversationEntity.user_id == user_id,
                ConversationEntity.deleted == 0,
                ChatMessageEntity.role == "user",
                ChatMessageEntity.deleted == 0,
                ChatMessageEntity.create_time >= start,
                ChatMessageEntity.create_time < end,
            )
            .order_by(ChatMessageEntity.create_time.asc())
            .limit(MAX_MESSAGES)
        )).scalars().all()

    return [str(row or "").strip() for row in rows if row and str(row).strip()]


def _pick_messages(dto: EmotionDiaryGenerateDto, day: date) -> Tuple[List[str], bool]:
    """返回 (参与生成的用户原话, 是否走查库模式)。"""
    if dto.messages is not None:
        # 直接传入模式：只采信 role=user，其余丢弃。assistant 回复里的数字和
        # 结论可能是模型推测的，喂进去等于把臆测当证据。
        picked = [
            m.content.strip()
            for m in dto.messages
            if m.role == "user" and m.content and m.content.strip()
        ]
        return picked, False
    if dto.user_id is None:
        raise BusinessException(message="messages 与 user_id 至少给一个", code=400)
    return [], True  # 查库模式，交给调用方 await _load_user_messages


def _trim_messages(messages: List[str]) -> List[str]:
    """控制 prompt 体积：单条过长截断，总量超上限时丢最早的。"""
    trimmed = [m[:MAX_SINGLE_MSG_CHARS] for m in messages]
    total = 0
    kept: List[str] = []
    for item in reversed(trimmed):
        total += len(item)
        if total > MAX_PROMPT_CHARS:
            break
        kept.append(item)
    return list(reversed(kept))


def _extract_json(text: str) -> Optional[Dict[str, Any]]:
    """从模型输出里抠出 JSON 对象。

    8B 模型偶尔会在 JSON 外面裹 ```json 代码块或一句「好的」，直接 json.loads
    会失败；这里依次尝试原文、去代码块、截首尾花括号。三次都不成才判降级。
    """
    raw = (text or "").strip()
    if not raw:
        return None

    candidates = [raw]
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", raw, re.DOTALL | re.IGNORECASE)
    if fenced:
        candidates.append(fenced.group(1).strip())
    left, right = raw.find("{"), raw.rfind("}")
    if 0 <= left < right:
        candidates.append(raw[left:right + 1])

    for candidate in candidates:
        try:
            obj = json.loads(candidate)
            if isinstance(obj, dict):
                return obj
        except (ValueError, TypeError):
            continue
    return None


def _coerce(obj: Dict[str, Any], user_id: Optional[int], day: date, count: int, degraded: bool) -> EmotionDiaryDto:
    """把模型输出收敛成稳定字段；类型不对的按最保守值处理，不让脏数据进健康库。"""
    mood = obj.get("mood")
    mood = mood if isinstance(mood, str) and mood in VALID_MOODS else "平静"

    try:
        intensity = int(obj.get("intensity") or 0)
    except (TypeError, ValueError):
        intensity = 0
    intensity = max(0, min(MAX_INTENSITY, intensity))

    try:
        score = int(obj["score"]) if obj.get("score") is not None else None
    except (TypeError, ValueError):
        score = None
    if score is not None and not 1 <= score <= MAX_SCORE:
        score = None

    tags = obj.get("tags")
    tags = [str(t).strip() for t in tags if str(t).strip()] if isinstance(tags, list) else []
    tags = tags[:MAX_TAGS]

    should_write = bool(obj.get("should_write")) and intensity >= 2 and not degraded
    title = str(obj.get("title") or "").strip() or None
    content = str(obj.get("content") or "").strip() or None
    if not should_write:
        title = content = None
    elif not content:
        # 标了要写却没正文：宁可不写，也不给健康服务一条空日记
        should_write = False
        title = None

    quote = str(obj.get("source_quote") or "").strip() or None
    if not should_write:
        quote = None

    return EmotionDiaryDto(
        user_id=user_id,
        record_date=day.isoformat(),
        mood=mood,
        intensity=intensity,
        score=score,
        tags=tags,
        should_write=should_write,
        title=title,
        content=content,
        source_quote=quote,
        message_count=count,
        degraded=degraded,
    )


def _empty_result(user_id: Optional[int], day: date, degraded: bool = False) -> EmotionDiaryDto:
    """没有消息、或模型输出彻底解析不出来时的安全结果：这一天没情绪。"""
    return EmotionDiaryDto(
        user_id=user_id,
        record_date=day.isoformat(),
        mood="平静",
        intensity=0,
        score=None,
        tags=[],
        should_write=False,
        message_count=0,
        degraded=degraded,
    )


async def generate_emotion_diary_service(dto: EmotionDiaryGenerateDto) -> Result[EmotionDiaryDto]:
    """生成某一天的情绪日记；正常返回 Result.success，参数/服务错误抛业务异常。"""
    day = _parse_day(dto.date)
    messages, from_db = _pick_messages(dto, day)
    if from_db:
        messages = await _load_user_messages(int(dto.user_id), day)

    if not messages:
        # 当天没说话：不调模型，直接回「平静」。定时任务拿这个结果也能
        # 按 (user_id, date) 幂等落一条日历着色，不必特意区分「没聊」和「没情绪」。
        return Result.success(data=_empty_result(dto.user_id, day))

    messages = _trim_messages(messages)
    transcript = "\n".join(f"{i + 1}. {m}" for i, m in enumerate(messages))

    llm = ChatLlmManager.get_chat_llm()
    # langchain_core 1.x 的 ainvoke 只接受 PromptValue / str / list[BaseMessage]，
    # 单个 HumanMessage 会报 ValueError——与 gate/planner 同一个坑。
    try:
        output = await llm.ainvoke([
            SystemMessage(content=EMOTION_DIARY_SYSTEM_PROMPT),
            HumanMessage(content=f"目标日期：{day.isoformat()}\n\n这一天用户说过的话：\n{transcript}"),
        ])
        text = output.content if isinstance(output.content, str) else str(output.content)
    except Exception as exc:
        # 模型服务挂了不能让定时任务整体失败：降级为「这一天没情绪」，
        # 健康服务照常落库，下一天重新提炼即可。日志留全供排查。
        logger.warning("情绪日记 LLM 调用失败，降级为空结果：user=%s date=%s err=%s",
                       dto.user_id, day, exc)
        empty = _empty_result(dto.user_id, day, degraded=True)
        empty.message_count = len(messages)
        return Result.success(data=empty)

    obj = _extract_json(text)
    if obj is None:
        logger.warning("情绪日记模型输出解析失败，降级为空结果：user=%s date=%s output=%s",
                       dto.user_id, day, text[:300])
        empty = _empty_result(dto.user_id, day, degraded=True)
        empty.message_count = len(messages)
        return Result.success(data=empty)

    return Result.success(data=_coerce(obj, dto.user_id, day, len(messages), degraded=False))
