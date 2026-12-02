"""中断（停止生成）相关的服务层。

集中放置中断信号的全部读写：键规则、写入、读取、清除，以及接口用的服务函数。
不放在 agent/ 下——agent 目录只放图的运行逻辑，这里是「发信号」的数据访问。

存储形态：一个会话一个键，值为 `1`（请求中断）/ `0`（不中断），带 TTL。

键为什么按 conversation_id 拼：
- 前端点「停止」时手上只有会话ID，拿不到本轮 run 的内部标识；
- 节点侧同样只能从 `config.configurable` 拿到 conversation_id；
- conversation_id 是全局唯一自增主键，不会跨用户撞键，所以不必再拼 user_id。

TTL 必须带：用户点过一次停止后信号不能永久留着，否则下一轮对话一开局
就被判成「已中断」。过期时间见 REDIS_STOP_TTL（默认 600s）。
"""
from app.core.settings import settings
from app.db.redis.client import get_redis_client
from app.exception.exceptions import BusinessException
from app.schemas.web.result import Result

# 与前端/文档约定的字面值，不要改成 "true"/"false"
STOP_ON = "1"
STOP_OFF = "0"


def stop_key(conversation_id: int) -> str:
    """中断信号的 Redis 键；节点侧读信号时也走这里，保证两边拼法一致。"""
    return f"{settings.REDIS_STOP_KEY_PREFIX}{conversation_id}"


async def set_interrupt(conversation_id: int, interrupted: bool) -> bool:
    """写中断信号。

    不抛异常：Redis 不可用时返回 False，由调用方决定是否提示用户
    （停止请求「没送达」和「已送达」对前端是两种结果，必须能区分）。

    :return: 是否真正写入 Redis
    """
    client = await get_redis_client()
    if client is None:
        return False

    try:
        await client.set(
            stop_key(conversation_id),
            STOP_ON if interrupted else STOP_OFF,
            ex=settings.REDIS_STOP_TTL,
        )
        return True
    except Exception as e:
        print(f"⚠️ 写入中断信号失败 conversation={conversation_id}: {e}", flush=True)
        return False


async def has_interrupt(conversation_id: int) -> bool:
    """读中断信号。

    读失败与「没有信号」等价处理（fail-open）：中断是锦上添花的能力，
    不能因为缓存抖一下就把正常对话掐掉。
    """
    client = await get_redis_client()
    if client is None:
        return False

    try:
        return await client.get(stop_key(conversation_id)) == STOP_ON
    except Exception as e:
        print(f"⚠️ 读取中断信号失败 conversation={conversation_id}: {e}", flush=True)
        return False


async def clear_interrupt(conversation_id: int) -> None:
    """删除信号键（本轮收尾、或新一轮开始时兜底清理）。"""
    client = await get_redis_client()
    if client is None:
        return

    try:
        await client.delete(stop_key(conversation_id))
    except Exception as e:
        print(f"⚠️ 清除中断信号失败 conversation={conversation_id}: {e}", flush=True)


async def set_interrupt_service(conversation_id: int, interrupted: bool) -> Result[None]:
    """接口用：写入/撤销某会话的中断信号。

    :param conversation_id: 会话ID，同时是信号键的后缀
    :param interrupted: True 写 "1"（请求中断），False 写 "0"（撤销）
    :return: 统一响应
    :raises BusinessException: Redis 不可用或写入失败（503）——
            这种情况必须让前端知道，否则用户以为已经停了、实际还在生成
    """
    stored = await set_interrupt(conversation_id, interrupted)
    if not stored:
        raise BusinessException(message="中断信号写入失败，请稍后重试", code=503)

    return Result.success(message="已请求中断" if interrupted else "已撤销中断")
