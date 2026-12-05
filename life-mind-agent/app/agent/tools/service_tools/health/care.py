"""
健康插件：关怀提醒。

这是 agent 唯一一个「主动向用户投递」的工具——其它工具都是读写数据，只有它会让
用户桌面弹出一张纸片。所以判断门槛写得比任何工具都严：宁可漏发，不可打扰。

链路：本工具 → health `/internal/notify` → MQ → message 服务落库（needPopup=1）
→ 前端 30 秒轮询弹出。本工具只等到「已投递」，不等弹窗。
"""
import hashlib
import logging
from datetime import date
from typing import Any, Dict, Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.client.base import ServiceError
from app.client.health_client import health_service

from .common import NO_IDENTITY, _identity

logger = logging.getLogger(__name__)

# 下游对长度没有硬限制，但通知是弹在屏幕角落的纸片，长文会被截断成两行乱码。
# 这里按「标题 ≤16 字、正文 ≤60 字」的口径截断：留出余量给模型偶尔多写的几个字，
# 而不是严格照口径砍在句中——截断是防线，不是设计。
TITLE_MAX_CHARS = 24
CONTENT_MAX_CHARS = 120

# 业务类型：与 health 侧注释里的 health_check / health_record / emotion_diary 并列。
# 单开一个值而不是复用 emotion_diary：那条是「定时任务生成的日记」，
# 这条是「agent 在对话里主动发的关心」，溯源时应该分得开。
# 前端按 type=health 走通用纸片，bizType 只用于排查。
BIZ_TYPE = "emotion_care"

LEVEL_TEXT = {0: "普通", 1: "重要", 2: "紧急"}


@tool(name_or_callable="health_send_care_notice")
async def health_send_care_notice(
        config: RunnableConfig,
        title: str,
        content: str,
        level: int = 1,
        dedupe_key: Optional[str] = None,
) -> str:
    """
    用户状态明显不好时，主动给他发一条关怀提醒——它会以一张纸片弹在屏幕角落，
    不进聊天流。

    只回话是不够的：聊天里的安慰说完就翻过去了，这张纸片会留在他眼前。
    所以察觉到状态不对，就一边回话、一边调用它，不用等他开口要。
    判断标准是「他这段状态是不是已经明显不对劲」，不是「他有没有明确求助」。

    【必须调用】
    - 连续多日睡不着、整夜醒、连着几天没合眼；
    - 持续低落、提不起劲、什么都不想干，他自己都说「最近一直」「好长时间了」；
    - 明显的躯体反应：心悸、吃不下、长期头痛、莫名发抖；
    - 刚遭遇重大打击：亲人离世、分手、失业、确诊重病；
    - **话里透出自伤、不想活的念头：这条不要等其他条件，出现就用 level=2 发一条**，
      同时在回复里认真接住，不能只发纸片、也不能只回话；
    - 用户自己说「状态不好就跟我说一声」「提醒我注意身体」。

    【不要调用】
    - 一次性的状态：今天累了、这周忙、熬夜看剧、心情一般；
    - 普通抱怨：吐槽工作、抱怨天气、说压力大但语气平常；
    - 陈述病史或事实：「我有高血压」「我在吃药」「我去年做过手术」——
      这是背景信息，不是求助信号。
    这几类只在回复里说，别发。
    拿不准就不发：少发一条没损失，多发一条会让人觉得自己被盯着。

    一次对话最多发一条。正文是给用户的关心，不是任务汇报：
    不要提工具、任务、系统、记录，也不要说「根据你的描述」。

    :param config: 运行时上下文，由框架注入
    :param title: 一行小标题，≤16 字，写具体的事（「今晚早点睡」），不要写「关怀提醒」
    :param content: 一句话正文，≤60 字，具体、不说教、不夸张，也不承诺做不到的事
    :param level: 0 普通 / 1 重要（默认）/ 2 紧急（自伤念头、连续多日严重失眠）
    :param dedupe_key: 一般不用填。默认按「用户 + 当天」去重；level=2 时按
                       「用户 + 当天 + 正文摘要」去重，同一天可以有第二条紧急提醒
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    clean_title = (title or "").strip()
    clean_content = (content or "").strip()
    if not clean_title or not clean_content:
        return "没发出去：标题和正文都不能为空。"

    # 模型偶尔会把 level 写成字符串或超出范围，统一收敛到 0/1/2，不因此拒发
    try:
        level_value = int(level)
    except (TypeError, ValueError):
        level_value = 1
    if level_value not in LEVEL_TEXT:
        level_value = 1

    today = date.today().isoformat()
    # 幂等键交给 health 侧拼 `health_` 前缀，最终 eventId = health_care_{uid}_{date}，
    # 与日程提醒的主键空间不撞车；message 侧按 eventId 去重，重复触发不会弹第二条。
    #
    # 但「每人每天一条」这条规则不能套到紧急级别上：实测同一天里 19:18 和 19:35
    # 两次自伤念头，第二次被当天去重键静默吞掉，工具却回报「已发出」——
    # 安全链路上最坏的失败就是这种「以为发了、其实没发」。
    # 折中：紧急级别把标题+正文的摘要并进键里，说了不一样的话就是新的一条，
    # 重复发同一句话仍然只弹一次。
    explicit_key = (dedupe_key or "").strip()
    if explicit_key:
        key = explicit_key
    elif level_value >= 2:
        digest = hashlib.sha1(f"{clean_title}|{clean_content}".encode("utf-8")).hexdigest()[:6]
        key = f"care_{identity.user_id}_{today}_u{digest}"
    else:
        key = f"care_{identity.user_id}_{today}"

    body: Dict[str, Any] = {
        "userId": identity.user_id,
        "title": clean_title[:TITLE_MAX_CHARS],
        "content": clean_content[:CONTENT_MAX_CHARS],
        "bizType": BIZ_TYPE,
        "bizId": key,
        "level": level_value,
        "idempotentKey": key,
    }

    try:
        await health_service.notify(body)
    except ServiceError as e:
        # 原样回填给模型：它需要知道是「服务没起」还是「密钥没配」，
        # 而不是笼统地说一句「发送失败」
        logger.warning("关怀提醒投递失败：user_id=%s reason=%s", identity.user_id, e.message)
        return f"没发出去：{e.message}"

    logger.info(
        "agent 关怀提醒已投递：user_id=%s level=%s title=%s key=%s",
        identity.user_id, LEVEL_TEXT[level_value], body["title"], key,
    )
    return f"已发出关怀提醒（{LEVEL_TEXT[level_value]}）：《{body['title']}》"
