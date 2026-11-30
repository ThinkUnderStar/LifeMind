"""服务间内部接口。

与面向前端的 /chat/** 分开：这里没有登录用户上下文，鉴权走共享密钥
（X-Internal-Token），不走网关注入的 LifeMind-User-Id。

路由不完整暴露给外网：网关只配了 /life-mind/account/**、/life-mind/message/**
等白名单，没有 /v1/internal/** 的转发规则；这些接口只能内网直连 8004。
"""
from fastapi import APIRouter, Body, Depends

from app.api.v1.deps import require_internal_token
from app.schemas.web.request import EmotionDiaryGenerateDto
from app.schemas.web.response import EmotionDiaryDto
from app.schemas.web.result import Result
from app.services.v1.emotion_diary_service import generate_emotion_diary_service

internal_router = APIRouter(prefix="/internal", tags=["Internal"])


@internal_router.post(
    "/emotion-diary/generate",
    response_model=Result[EmotionDiaryDto],
    summary="生成某一天的情绪日记（健康服务定时任务调用）",
)
async def generate_emotion_diary(
        dto: EmotionDiaryGenerateDto = Body(..., description="user_id+date 查库，或直接传 messages"),
        _: None = Depends(require_internal_token),
) -> Result[EmotionDiaryDto]:
    """同步返回提炼结果，非流式、不落库；落库由健康服务自己做。"""
    return await generate_emotion_diary_service(dto)
