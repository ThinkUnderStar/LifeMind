"""Redis 客户端：懒加载 + 进程内单例 + 连接失败熔断。

为什么与 milvus 的 client.py 不一样：

- Milvus 是**必需依赖**，所以在 lifespan 里预建，拿不到就抛 RuntimeError（fail-closed）。
- Redis 在这个项目里只承载「中断信号」这类可丢的短期状态，属于**可选依赖**。
  连不上必须退化成「没有信号」继续跑，绝不能让对话 500（fail-open）。

因此这里不提供 init_xxx()，只在第一次真正用到时连接；连不上返回 None，
并在 REDIS_RETRY_COOLDOWN 秒内不再重试，避免每个请求都吃一次 1s 连接超时。

redis-py 的 Redis 实例内部自带连接池，对象本身就是「组件」，
不需要像 MySQL 那样再套一层 session。
"""
import asyncio
import time
from typing import Optional

from app.core.settings import settings

try:
    from redis.asyncio import Redis
    from redis.asyncio.retry import Retry as AsyncRetry
    from redis.backoff import NoBackoff
    _REDIS_IMPORTED = True
except ImportError:  # 未安装 redis 包时整个模块仍可导入，调用方按「无缓存」处理
    Redis = None  # type: ignore[assignment]
    AsyncRetry = None  # type: ignore[assignment]
    NoBackoff = None  # type: ignore[assignment]
    _REDIS_IMPORTED = False

# 全局单例。None 表示尚未连接（或连接失败且仍在熔断窗口内）
_client: Optional["Redis"] = None
# 并发首用时只允许一个协程建连接池；redis-py 不会帮忙合并重复创建的池
_lock: Optional[asyncio.Lock] = None
# 熔断截止时刻（time.monotonic），小于它时直接返回 None，不再尝试连接
_next_retry_at: float = 0.0


async def get_redis_client() -> Optional["Redis"]:
    """外部唯一入口：返回可用的 Redis 客户端，拿不到返回 None。

    永远不抛异常，调用方只需判空。
    """
    global _client, _lock, _next_retry_at

    if _client is not None:
        return _client
    if not _REDIS_IMPORTED:
        return None
    if time.monotonic() < _next_retry_at:
        return None

    if _lock is None:
        _lock = asyncio.Lock()

    async with _lock:
        # 双检：等锁期间可能已被别的协程建好
        if _client is not None:
            return _client
        if time.monotonic() < _next_retry_at:
            return None

        client = None
        try:
            client = Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                password=settings.REDIS_PASSWORD or None,
                db=settings.REDIS_DB,
                decode_responses=True,
                max_connections=settings.REDIS_MAX_CONNECTIONS,
                protocol=settings.REDIS_PROTOCOL,
                # 超时必须设：节点入口每轮要查好几次，默认无超时会把节点拖死
                socket_timeout=settings.REDIS_SOCKET_TIMEOUT,
                socket_connect_timeout=settings.REDIS_SOCKET_TIMEOUT,
                # 关闭客户端内置重试：redis-py 8.x 默认 retries=10 + 指数退避，
                # 服务端不可达时会连续重试十余次（实测首次失败要 15.6s）。
                # 本模块的语义是「连不上立即降级」，重试交给上面的熔断窗口，不在这里做。
                retry=AsyncRetry(NoBackoff(), 0),
            )
            await client.ping()
        except Exception as e:
            _next_retry_at = time.monotonic() + settings.REDIS_RETRY_COOLDOWN
            if client is not None:
                try:
                    await client.aclose()
                except Exception:
                    pass
            print(
                f"⚠️ Redis 连接失败，{settings.REDIS_RETRY_COOLDOWN:g}s 内不再重试，"
                f"相关功能降级为无缓存: {e}",
                flush=True,
            )
            return None

        _client = client
        print(
            f"✅ Redis 客户端连接成功: {settings.REDIS_HOST}:{settings.REDIS_PORT}"
            f"/{settings.REDIS_DB}",
            flush=True,
        )
        return _client


async def close_redis_client() -> None:
    """关闭连接池。懒加载对象没有天然的释放点，由 lifespan 关停段调用。"""
    global _client
    if _client is None:
        return
    client, _client = _client, None
    try:
        await client.aclose()
        print("✅ Redis 客户端已关闭", flush=True)
    except Exception as e:
        print(f"Redis 客户端关闭失败（进程即将退出，可忽略）: {e}", flush=True)
