"""
日程插件：批量操作。

服务端逐条回报成功与失败（一条失败不回滚已成功的），所以这里也必须逐条转述，
否则模型只能对用户说「部分失败」，等于没说。
"""
import logging
from typing import List

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.client.base import ServiceError
from app.client.schedule_client import schedule_service

from .common import NO_IDENTITY, _fmt_batch, _identity

logger = logging.getLogger(__name__)


@tool(name_or_callable="schedule_batch_complete")
async def schedule_batch_complete(
        config: RunnableConfig,
        item_ids: List[int],
        completed: bool = True,
) -> str:
    """
    一次把多条事项标记完成（或撤销完成）。

    什么时候该用：用户说「今天的待办全做完了」「这些都不用做了」，
    或者你要对一批 id 做同样的状态变更。

    能一次调用就不要循环单条：循环是 N 次请求，中途失败会留下
    「一半完成一半没有」且没法解释的状态。这个工具逐条回报，
    哪几条成功、哪几条为什么失败都会告诉你，可以如实转述给用户。

    :param config: 运行时上下文，由框架注入
    :param item_ids: 事项ID列表，最多 100 条
    :param completed: true-全部标记完成（默认） false-全部撤销完成
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY
    if not item_ids:
        return "没有给出事项ID，这次调用被忽略了。"

    try:
        result = await schedule_service.batch_complete(identity, item_ids, completed)
    except ServiceError as e:
        return f"批量操作失败：{e.message}"

    logger.info("agent 批量变更完成状态：user_id=%s count=%s completed=%s",
                identity.user_id, len(item_ids), completed)
    return _fmt_batch(result, "标记完成" if completed else "撤销完成")



@tool(name_or_callable="schedule_batch_delete")
async def schedule_batch_delete(config: RunnableConfig, item_ids: List[int]) -> str:
    """
    一次删除多条事项。

    什么时候该用：用户说「把上周那些过期的待办都删了」，或者清理重复项。
    拿不到确切 id 时，先用查询工具筛出来，再拿 id 调这个。

    :param config: 运行时上下文，由框架注入
    :param item_ids: 事项ID列表，最多 100 条
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY
    if not item_ids:
        return "没有给出事项ID，这次调用被忽略了。"

    try:
        result = await schedule_service.batch_delete(identity, item_ids)
    except ServiceError as e:
        return f"批量删除失败：{e.message}"

    logger.info("agent 批量删除事项：user_id=%s count=%s", identity.user_id, len(item_ids))
    return _fmt_batch(result, "批量删除")
