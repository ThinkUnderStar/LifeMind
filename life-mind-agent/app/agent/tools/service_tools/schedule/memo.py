"""
日程插件：备忘录。

没有时间点、也不需要打勾的随手记。带时间的安排走 items / series 那两组的工具，
混用会让用户在该看到的地方看不到。
"""
import logging
from typing import Any, Dict, Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.client.base import ServiceError
from app.client.schedule_client import schedule_service

from .common import MAX_PAGE_SIZE, NO_IDENTITY, _fmt_memo, _identity

logger = logging.getLogger(__name__)


@tool(name_or_callable="schedule_memo_create")
async def schedule_memo_create(
        config: RunnableConfig,
        content: str,
        title: Optional[str] = None,
        tags: Optional[str] = None,
        pinned: Optional[bool] = None,
) -> str:
    """
    记一条备忘录：没有明确时间点、也不需要打勾的随手记。

    什么时候该用：用户说「记一下这个想法」「备忘：身份证放在抽屉第二层」
    「记一下他家孩子叫乐乐」——内容要留下，但没有截止时间、不做完也不会有负罪感。

    什么时候不该用：带时间的安排用日程/待办工具，混着用会让用户在该看到的地方看不到。

    :param config: 运行时上下文，由框架注入
    :param content: 正文，必填
    :param title: 标题，可空
    :param tags: 标签，逗号分隔，如「工作,灵感」
    :param pinned: true 表示置顶
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    body: Dict[str, Any] = {"content": content}
    if title:
        body["title"] = title
    if tags:
        body["tags"] = tags
    if pinned is not None:
        body["pinned"] = 1 if pinned else 0

    try:
        memo = await schedule_service.create_memo(identity, body)
    except ServiceError as e:
        return f"记录失败：{e.message}"

    logger.info("agent 创建备忘录：user_id=%s memo_id=%s", identity.user_id, (memo or {}).get("id"))
    return f"已记录，{_fmt_memo(memo)}"



@tool(name_or_callable="schedule_memo_update")
async def schedule_memo_update(
        config: RunnableConfig,
        memo_id: int,
        title: Optional[str] = None,
        content: Optional[str] = None,
        tags: Optional[str] = None,
        pinned: Optional[bool] = None,
) -> str:
    """
    修改一条备忘录，只传要改的字段（置顶也走这里）。

    什么时候该用：用户说「把那条备忘改成…」「把身份证那条置顶」。

    正文不能改成空：一条没有内容的备忘录没有意义，想清掉就直接删除。

    :param config: 运行时上下文，由框架注入
    :param memo_id: 备忘录ID
    :param title: 新标题
    :param content: 新正文
    :param tags: 新标签，逗号分隔
    :param pinned: true-置顶 false-取消置顶
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    body: Dict[str, Any] = {"id": memo_id}
    if title is not None:
        body["title"] = title
    if content is not None:
        body["content"] = content
    if tags is not None:
        body["tags"] = tags
    if pinned is not None:
        body["pinned"] = 1 if pinned else 0

    if len(body) == 1:
        return "没有要修改的内容，这次调用被忽略了。"

    try:
        memo = await schedule_service.update_memo(identity, body)
    except ServiceError as e:
        return f"修改失败：{e.message}"

    logger.info("agent 修改备忘录：user_id=%s memo_id=%s", identity.user_id, memo_id)
    return f"已修改，{_fmt_memo(memo)}"



@tool(name_or_callable="schedule_memo_delete")
async def schedule_memo_delete(config: RunnableConfig, memo_id: int) -> str:
    """
    删除一条备忘录。

    什么时候该用：用户说「那条备忘不用了，删掉」。

    :param config: 运行时上下文，由框架注入
    :param memo_id: 备忘录ID
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    try:
        await schedule_service.delete_memo(identity, memo_id)
    except ServiceError as e:
        return f"删除失败：{e.message}"

    logger.info("agent 删除备忘录：user_id=%s memo_id=%s", identity.user_id, memo_id)
    return f"已删除备忘录 id={memo_id}。"



@tool(name_or_callable="schedule_memo_get")
async def schedule_memo_get(config: RunnableConfig, memo_id: int) -> str:
    """
    查一条备忘录的完整内容。

    什么时候该用：已知 id，要看全文（列表里只有摘要）。

    :param config: 运行时上下文，由框架注入
    :param memo_id: 备忘录ID
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    try:
        memo = await schedule_service.get_memo(identity, memo_id)
    except ServiceError as e:
        return f"查询失败：{e.message}"

    return _fmt_memo(memo)



@tool(name_or_callable="schedule_memo_list")
async def schedule_memo_list(
        config: RunnableConfig,
        keyword: Optional[str] = None,
        tags: Optional[str] = None,
        page_num: Optional[int] = None,
        page_size: Optional[int] = None,
) -> str:
    """
    分页查询备忘录。

    什么时候该用：用户问「我之前记过什么」「我关于车贷的备忘在哪」。

    :param config: 运行时上下文，由框架注入
    :param keyword: 标题/正文关键词
    :param tags: 标签，包含匹配
    :param page_num: 页码，从 1 开始
    :param page_size: 每页条数，默认 20，上限 50
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    params = {
        "keyword": keyword,
        "tags": tags,
        "pageNum": page_num or 1,
        "pageSize": min(page_size or 20, MAX_PAGE_SIZE),
    }

    try:
        page = await schedule_service.list_memos(identity, params)
    except ServiceError as e:
        return f"查询失败：{e.message}"

    records = (page or {}).get("records") or []
    if not records:
        return "没有找到符合条件的备忘录。"

    lines = [f"共 {page.get('total')} 条，本页 {len(records)} 条："]
    lines.extend(f"- {_fmt_memo(memo)}" for memo in records)
    return "\n".join(lines)
