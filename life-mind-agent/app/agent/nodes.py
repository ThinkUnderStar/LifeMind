"""
Agent 图节点集合（add_node 注册 17 个：编号 N1–N16，外加 gate 的分支节点 violation_reply；
拓扑与条件边见 graph.py）。

按职责分组：
- 入口与分流：save_human_session_memory（用户消息落库）、generate_task_bind_id（本轮对话的任务绑定 UUID，
  写进 State，供 AI 消息与任务共用）、gate（三分类 0违规/1纯对话/2任务）、
  violation_reply（违规写死回复，不调模型）
- 记忆装配：relevant_user_memories（用户级记忆，读 PG store）由 gate 的条件边触发，
  context_build 读取后渲染进唯一那条 SystemMessage；本会话旧片段改由任务链里的
  recall_memory 工具按需捞取，不再每轮固定召回
- 任务分支：planner（结构化输出任务清单并落库）、assemble（挑 pending 任务置 running）、
  llm_node（带工具的执行模型，只看 task_messages）、approval_gate（人工确认，唯一 interrupt）、
  run_tool（回填 ToolMessage，只写 task_messages）、check_step（队列推进 + 写 result）、
  finalize（任务分支收尾压缩）
- 收尾与压缩：responder（给用户看的回复，不绑工具）、save_ai_session_memory（AI 回复落库）、
  compress_conversation（N16，全路径末端按 token 阈值裁剪 checkpoint 里的旧消息）

设计约定：
1. 节点内双写，且两库要么都写、要么都不写：MySQL 用 flush 拿自增 id 与库时间（向量行的回溯键），
   事务保持打开，等 Milvus 写完再 commit；中途任一步抛异常就 rollback 并原样抛出，交给全局异常处理器。
   这意味着记忆写失败会让这一轮请求整体失败（前端收到错误、可整轮重试），而不是静默只存一半。
2. 节点手动开 MySQL 会话（session_scope）：图节点拿不到 FastAPI 的请求级 session，
   只有 config，只能自己管一段会话的事务边界。
3. 一会话一 collection（物理隔离）：集合名 = {SESSION_MEMORY_COLLECTION}_{user_id}_{conversation_id}，
   写入侧首次落库时懒建表并 load，检索侧只认这一个集合；取错名字读不到别人的行。
   user_id / conversation_id 标量仍写进 metadata 作冗余校验，但不再承担隔离。
   代价是集合为重资源（独立索引 + 常驻 load），删除会话时要 drop、长期空闲可 release。
4. 主键由 Milvus 生成（auto_id），节点不构造、不传 id：一条消息切多少块就有多少行，
   每行拿到自己的主键，不会互相覆盖。业务侧的回溯键是标量字段 message_id / chunk_index。
   代价是主键不承载业务含义，`upsert` 无从下手——节点重放会重复写行，要收口只能按
   message_id 过滤删除后重写，或从 MySQL 全量重建索引。
"""
import asyncio
import datetime
import hashlib
import json
import logging
import uuid
from typing import Any, List, Dict

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, RemoveMessage, SystemMessage, ToolMessage
from langchain_core.messages.utils import count_tokens_approximately, trim_messages
from langchain_core.runnables import RunnableConfig

from langgraph.types import interrupt, Command
from pymilvus import CollectionSchema, DataType, FieldSchema
from pymilvus.milvus_client import IndexParams
from sqlalchemy import Select, select, text

from app.agent.prompts import (
    GATE_CARE_PROMPT,
    GATE_KB_PROMPT,
    KB_EXECUTION_PROMPT,
    PLANNER_BACKGROUND_TEMPLATE,
    PLANNER_CARE_PROMPT,
    PLANNER_KB_PROMPT,
    VIOLATION_REPLY,
    SYSTEM_PROMPT_TEMPLATE,
    TASK_EXECUTION_SYSTEM_PROMPT,
    GATE_SYSTEM_PROMPT,
    PLANNER_SYSTEM_PROMPT, INTERRUPT_REPLY,
)
from app.component_manager.agent_component import ChatLlmWithToolsManager, GateLlmManager, PlannerLlmManager, \
    ChatLlmManager
from app.core.settings import settings
from app.db.milvus.client import get_milvus_client
from app.db.mysql import ChatMessageEntity
from app.db.mysql.entities import AgentTaskEntity, ConversationEntity
from app.db.mysql.session import session_scope
from app.db.postgresql.session import get_store
from app.db.redis.client import get_redis_client
from app.rag.memory.document_processor import llm_memory_processor
from app.rag.memory.embedding import embedding_docs
from app.rag.memory.vector_store import vector_store
from app.schemas.graph.state import State, TaskItem
from app.services.v1.knowledge_base_service import kb_context_text
from app.services.v1.session_service import DEFAULT_SESSION_TITLE, derive_title
from app.util.any_to_str import user_memories_to_str, task_list_to_str, \
    task_list_to_executor_prompt, task_list_to_interrupted_str

from app.agent.tools import (
    describe_user_memory_delete,
    save_user_memory,
    update_tasks,
    USER_MEMORY_NAMESPACE,
)
from app.agent.service_catalog import describe_tool_target, find_tool, is_plugin_enabled, \
    is_sensitive_tool, plugin_of_tool, PLUGIN_TOOLS
from app.agent.plugin_board import render_plugin_board

logger = logging.getLogger(__name__)

# Milvus 的 VARCHAR max_length 按「字节」算而不是字符：一个中文字占 3 字节，
# 按字符数截断照样会超限并抛 ParamError，所以统一按 UTF-8 字节裁。
# 正常切分后的 chunk 远小于这个值，这里只是最后一道保险。
MEMORY_TEXT_MAX_BYTES = 16384

# 用户级长期记忆在 store 里的命名空间，常量由 tools/agent_tools/memory.py 唯一定义、这里 import。
# 不在本模块另立一份：「写记忆」在 tools、「读记忆」在这里，两份各写一次漏改其中一处，
# 表现是「记忆写进去了但永远搜不到」，且不会报错。

# 每个会话一个 collection，按名字记住哪些已建表并 load。
# 用集合而不是单个 bool：新会话第一次写入时不能因为「别的会话建过了」就跳过建表。
# 不加锁：集合已按会话物理隔离，不同会话的首次写入落在不同的集合上，
# 一把全局锁只会把所有会话的首次写入串行化，挡不住任何真实冲突。
_ready_collections: set = set()

# 会话记忆 collection 的字段定义。写成模块级常量而不是函数里的局部变量：
# 它是 schema 的唯一来源，和 MEMORY_TEXT_MAX_BYTES、settings.MILVUS_DIMENSION 属于同一类东西——
# 数据，不是逻辑，摆在这里一眼能看全。
_SESSION_MEMORY_FIELDS = [
    # 主键交给 Milvus 生成（auto_id）：写入时不带 id，长消息切出的多块各自拿到
    # 独立主键，不存在「多块共用一个主键互相覆盖」的问题
    FieldSchema(name="id", dtype=DataType.INT64, is_primary=True, auto_id=True),
    FieldSchema(name="text", dtype=DataType.VARCHAR, max_length=MEMORY_TEXT_MAX_BYTES),
    FieldSchema(name="vector", dtype=DataType.FLOAT_VECTOR, dim=settings.MILVUS_DIMENSION),
    # 标量字段全部冗余存一份：检索时按 user_id 过滤、按 conversation_id 圈定范围，
    # 不必再去 MySQL 二次查询。message_id / chunk_index 是回溯键：
    # 按消息删除记忆、按序号拼回原文，都靠它们（主键是 Milvus 生成的大整数，不承载业务含义）
    FieldSchema(name="message_id", dtype=DataType.INT64),
    FieldSchema(name="chunk_index", dtype=DataType.INT32),
    FieldSchema(name="user_id", dtype=DataType.INT64),
    FieldSchema(name="conversation_id", dtype=DataType.INT64),
    FieldSchema(name="role", dtype=DataType.VARCHAR, max_length=16),
    FieldSchema(name="create_time", dtype=DataType.VARCHAR, max_length=32),
]


async def _check_interrupt_graph(conversation_id: int) -> bool:
    """
    检查用户是否调用中断接口，中断图的运行

    :return: 是否中断
    """
    client = await get_redis_client()
    if not client:
        logger.error("redis服务连接异常")
        return False

    try:
        interrupted = await client.get(settings.REDIS_STOP_KEY_PREFIX+str(conversation_id))

    except Exception:
        logger.error("redis拉取缓存数据异常")
        return False

    return False if (not interrupted) or interrupted == "0" else True


def _session_collection_name(user_id: int, conversation_id: int) -> str:
    """会话专属集合名：写入与检索共用这一个生成规则，取错名字就读不到别人的行。"""
    return f"{settings.SESSION_MEMORY_COLLECTION}_{user_id}_{conversation_id}"


async def drop_session_memory_collection(user_id: int, conversation_id: int) -> bool:
    """
    删除一个会话的向量集合（会话记忆清除 / 回溯重建时使用）。

    必须同时清掉 `_ready_collections`：那是个进程内缓存，drop 之后若还留着名字，
    下次写入会认为"表已建好"而跳过建表，随后写进一个不存在的集合里直接报错。

    多实例部署时其他进程的缓存无法同步，属于该缓存本身的已知局限；
    这里只保证当前进程的一致性。

    :param user_id: 用户ID
    :param conversation_id: 会话ID
    :return: 集合原本是否存在（不存在时是幂等成功，返回 False）
    """
    collection_name = _session_collection_name(user_id, conversation_id)
    client = get_milvus_client()

    existed = await client.has_collection(collection_name=collection_name)
    if existed:
        await client.drop_collection(collection_name=collection_name)

    _ready_collections.discard(collection_name)
    logger.info("会话记忆集合已清理：%s existed=%s", collection_name, existed)
    return existed


async def delete_session_memory_since(user_id: int, conversation_id: int, create_time_text: str) -> None:
    """
    删除某时间点及之后写入的会话切片（时间回溯用）。

    create_time 字段存的是 `isoformat(sep=" ")` 字符串，字典序等价于时间序，
    因此可以直接用 >= 比较，不必解析成时间类型。
    集合不存在时直接返回：说明这个会话还没产生过任何记忆，没什么可删。

    :param user_id: 用户ID
    :param conversation_id: 会话ID
    :param create_time_text: 分界时间，格式 "YYYY-MM-DD HH:MM:SS[.ffffff]"
    """
    collection_name = _session_collection_name(user_id, conversation_id)
    client = get_milvus_client()

    if not await client.has_collection(collection_name=collection_name):
        return

    # 双引号包住时间值：表达式里出现空格和冒号，不加引号会被当成运算符
    await client.delete(
        collection_name=collection_name,
        filter=f'create_time >= "{create_time_text}"',
    )
    logger.info("会话记忆切片已按时间清理：%s since=%s", collection_name, create_time_text)



# ============================== 内部工具函数 ==================================


async def _render_task_system_message(task_list: List[TaskItem], kb_context: str = "") -> SystemMessage:
    """把当前任务清单渲染成执行层的那条系统消息（task_messages[0]）。

    planner 初始化、assemble 每装配一步都会调它，用当时的 task_list 重新渲染：
    未完成任务带 id / 状态，已完成任务带结果，执行层模型据此知道还能调哪些任务。
    同时注入现算的当前时间（{now}）——任务目标里的「明天下午三点」要靠它换算成绝对日期。
    返回全新的 SystemMessage（无 id），调用方整表替换 task_messages[0] 即可。

    kb_context 非空时才注入知识库段落：这个会话传过资料，执行层才知道「问文档内容」
    应当走 search_knowledge_base，而不是凭常识答或反问用户。空串时该段整段消失
    （与关怀判据同一条原则：结构上不存在，不靠提示词说「不要用」）。
    """
    rendered = await TASK_EXECUTION_SYSTEM_PROMPT.ainvoke(
        {
            "now": _now_text(),
            "task_list": task_list_to_executor_prompt(task_list),
            "kb": KB_EXECUTION_PROMPT.format(kb=kb_context) if kb_context else "",
        }
    )
    return SystemMessage(content=rendered.to_string())


def _message_text(message: BaseMessage) -> str:
    """
    把消息内容规范化成纯文本。

    LangChain 的 content 可能是 str，也可能是多模态分块列表
    （[{"type": "text", ...}, {"type": "image_url", ...}]）。后者直接丢给 embedding 会报错，
    所以这里只抽文本段，图片/音频等非文本块不进向量库（原始内容在 MySQL 里仍完整保留）。

    :param message: 任意角色的消息对象
    :return: 纯文本内容，无文本段时返回空串
    """
    content = message.content
    if isinstance(content, str):
        return content

    parts: List[str] = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text", "")))

    return "\n".join(part for part in parts if part)


async def _save_session_memory(
        state: State,
        config: RunnableConfig,
        role: str,
        message_type: type,
) -> dict:
    """
    会话记忆写入的公共实现，人类消息与 AI 消息两个节点共用。

    流程（同一事务内）：定位消息 → 取 (user_id, conversation_id) → MySQL flush 出 id 与库时间 →
    交给 RAG 的 llm_memory_processor 切分 → 长度保险 → 确保 collection 存在 → embedding →
    写入 Milvus → commit。

    MySQL 用 flush 而不是先 commit：向量写失败时能整体回滚，不留「MySQL 有行、向量没有」的半截数据。
    任何一步抛异常都会 rollback 后原样抛出，交给全局异常处理器统一转成 Result 错误响应
    （前端收到失败可以整轮重试，比静默只写一半要好）。

    前置条件缺失（拿不到消息、内容为空、config 缺身份）不算异常，只记日志并返回空更新。

    :param state: 当前图状态
    :param config: 运行时配置，需带 configurable.user_id 与 conversation_id/thread_id
    :param role: 写入的角色标记，user / assistant
    :param message_type: 要保存的消息类型，HumanMessage / AIMessage
    :return: 状态更新字典；本节点不改状态，恒返回 {}
    """
    global _ready_collections

    # 倒序取最后一条目标消息：工具轮次等场景下 messages[-1] 未必就是本轮要存的那条
    message = next((m for m in reversed(state.messages) if isinstance(m, message_type)), None)
    if message is None:
        logger.warning("状态里没有 %s，跳过会话记忆写入", message_type.__name__)
        return {}

    # 不做 strip：原文就是原文，首尾空白也属于用户输入，落库后不该与应用层看到的版本不一致
    content = _message_text(message)
    if not content.strip():
        # 纯工具调用轮次的 AI 消息 content 为空，没有可回忆的信息，不必占一行向量
        logger.info("%s 内容为空，跳过会话记忆写入", role)
        return {}

    # 身份只认 config：user_id 由网关注入请求头后转成 config，conversation_id 就是 checkpointer
    # 的 thread_id（一个会话一条线程）。缺任何一个都放弃写入，绝不落到 default_user 之类的
    # 兜底空间里去污染别人的记忆
    configurable = config.get("configurable", {})
    user_id = configurable.get("user_id")
    conversation_id = configurable.get("conversation_id") or configurable.get("thread_id")

    if user_id is None or conversation_id is None:
        logger.error("会话记忆写入缺少 user_id/conversation_id，跳过：configurable=%s", configurable)
        return {}

    # 只有用户消息记录分支点：它是"这一轮从哪个快照开始"的锚，AI 回复用不上。
    # 值来自请求入口的 aget_state（见 chat_service._load_thread_state），首轮为空。
    from_checkpoint_id = configurable.get("from_checkpoint_id") if role == "user" else None

    try:
        user_id, conversation_id = int(user_id), int(conversation_id)
    except (TypeError, ValueError):
        logger.error("user_id/conversation_id 不是合法整数，跳过：user_id=%r conversation_id=%r",
                     user_id, conversation_id)
        return {}

    collection_name = _session_collection_name(user_id, conversation_id)

    async with session_scope() as db:
        # 任务绑定 UUID 只标在 AI 消息上：user / system 行一律留 NULL。
        # 这样 chat_message 里凡是 task_bind_id 非空的行，都是某一轮对话的 AI 回复，
        # agent_task.task_bind_id 与它相等的行就是这一轮产生的任务。
        entity = ChatMessageEntity(
            conversation_id=conversation_id,
            role=role,
            content=content,
            from_checkpoint_id=from_checkpoint_id,
            task_bind_id=state.task_bind_id if role == "assistant" else None,
        )
        db.add(entity)

        # flush 把 INSERT 发出去但不提交：先拿到自增 id 与库时间（向量行的回溯键），
        # 事务仍开着，后面 Milvus 失败才有得回滚
        await db.flush()
        await db.refresh(entity)

        # 用户首条消息落库时顺手给会话命名：列表里全是「新对话」时分不清哪个是哪个。
        # 只在标题仍是默认值时写，用户手动改过的名字绝不覆盖（这是他的命名权）。
        # 同一事务内更新，向量写失败会一起回滚；命名本身失败只记日志，不连累消息落库。
        if role == "user":
            try:
                conv = (await db.execute(
                    select(ConversationEntity).where(ConversationEntity.id == conversation_id)
                )).scalar_one_or_none()
                if conv is not None and conv.title == DEFAULT_SESSION_TITLE:
                    candidate = derive_title(content)
                    if candidate and candidate != DEFAULT_SESSION_TITLE:
                        conv.title = candidate
                        logger.info("会话自动命名：conversation_id=%s title=%s", conversation_id, candidate)
            except Exception:
                logger.warning("会话自动命名失败，保留默认标题：conversation_id=%s", conversation_id, exc_info=True)

        try:
            # 切分交给 RAG 侧统一处理：长消息在这里变成多块，切分规则只有那一份
            documents = await llm_memory_processor(entity, user_id)
            if not documents:
                logger.warning("消息 message_id=%s 切分后无内容，放弃本次写入", entity.id)
                await db.rollback()
                return {}

            # 长度保险：Milvus 的 VARCHAR max_length 按字节算，中文按字符截断照样超限，
            # 所以先编码再按字节切。正常切分后的 chunk 远小于上限，这里只防单块异常超长
            truncated_chunks = 0
            for document in documents:
                raw = document.page_content.encode("utf-8")
                if len(raw) > MEMORY_TEXT_MAX_BYTES:
                    document.page_content = raw[:MEMORY_TEXT_MAX_BYTES].decode("utf-8", errors="ignore")
                    truncated_chunks += 1

            if truncated_chunks:
                # 截断是数据损失，必须留痕，否则将来「召回内容不全」查不出原因
                logger.warning("消息 message_id=%s 有 %s/%s 块超出 %s 字节被截断",
                               entity.id, truncated_chunks, len(documents), MEMORY_TEXT_MAX_BYTES)

            # 每个会话一个集合：首次写入时懒建表并 load，按集合名记住已就绪的那些。
            # 不加锁：不同会话写不同集合，同一会话的消息逐条写入，不会有跨集合的争用。
            if collection_name not in _ready_collections:
                milvus_client = get_milvus_client()

                if not await milvus_client.has_collection(collection_name=collection_name):
                    # AUTOINDEX 由 Milvus 按数据量自动选索引，省掉手工调 nlist、
                    # 以及换环境后重建索引的麻烦
                    index_params = IndexParams()
                    index_params.add_index(field_name="vector", index_type="AUTOINDEX",
                                           metric_type="COSINE")
                    await milvus_client.create_collection(
                        collection_name=collection_name,
                        schema=CollectionSchema(_SESSION_MEMORY_FIELDS,
                                                description="会话记忆向量集合"),
                        index_params=index_params,
                    )
                    logger.info("会话记忆 collection 创建完成：%s", collection_name)

                # 检索/写入前必须 load；对已 load 的集合重复调用是幂等的
                await milvus_client.load_collection(collection_name=collection_name)
                _ready_collections.add(collection_name)

            embed = await embedding_docs(documents)
            await vector_store(embed, collection_name)

            # 向量写完才提交：MySQL 与 Milvus 至少保证「要么都写、要么都不写」这个方向
            await db.commit()
        except Exception:
            # 回滚要在本会话内显式做：session_scope 退出只是 close，不替调用方做决定
            await db.rollback()
            logger.error("会话记忆写入失败，已回滚 MySQL：conversation_id=%s role=%s content_len=%s",
                         conversation_id, role, len(content), exc_info=True)
            raise

    logger.info("会话记忆写入成功：collection=%s conversation_id=%s role=%s message_id=%s chunks=%s",
                collection_name, conversation_id, role, entity.id, len(documents))
    return {}


# ================================ 对外节点 ====================================


async def relevant_user_memories(state: State, config: RunnableConfig) -> dict:
    """
    检索用户级长期记忆，写成文本放进 State 字段，交给 context_build 统一渲染。

    位置：gate 条件边触发（违规分支不走），汇合点 context_build 读本字段填进
    SYSTEM_PROMPT_TEMPLATE 的 {memories}。
    本节点不碰 messages —— 渲染系统提示词是 N6 的职责，避免并行分支写同一 channel。

    取法：PG store 的 (USER_MEMORY_NAMESPACE, user_id) 命名空间 asearch，不做语义检索
    （store 未配 index_config 时 query 会被忽略），按更新时间取前若干条。

    Note:
        1. limit=200 是取最近 200 条，不是「全量」；条目一多会把系统提示撑大，
           真按本轮提问检索需要先给 store 配 index_config。
        2. 这里没有 try/except：store 异常会直接冒到全局异常处理器，整轮对话失败，
           与「记忆读失败不影响回答」的 fail-open 约定相反。
        3. user_id 用 == "" 判空判不出 None，显式传 None 时会拼出 (USER_MEMORY_NAMESPACE, "None")
           这个命名空间，表现是静默读不到记忆而不是报错。
        4. state.messages[0] 仍校验是不是 SystemMessage，但只用于前置检查，本节点不改它。

    :param state: 当前图状态
    :param config: 运行时配置，需带 configurable.user_id
    :return: {"relevant_user_memories": 文本}；前置条件缺失时是 {}
    """
    old_system = state.messages[0]
    if not isinstance(old_system, SystemMessage):
        logger.error("第一条消息不是系统提示此")
        return {}

    configurable = config.get("configurable", {})
    user_id = configurable.get("user_id","")
    if user_id == "":
        logger.error("未传入user_id")
        return {}

    name_space = (USER_MEMORY_NAMESPACE, str(user_id))
    items = await get_store().asearch(name_space, limit=200)
    user_memories = user_memories_to_str(items, with_key=True, max_chars=None)

    return {"relevant_user_memories": user_memories}


# 单条任务内最多让执行模型跑多少步（一步 = 一次带工具的模型调用）。
# 撞上就收口：不再调模型，直接产出说明文本，让 route_after_llm 判为无 tool_calls 走 check_step。
# 为什么需要：LangGraph 默认 recursion_limit 是 25，一次「猜日期 → 查列表 → 再猜」的空转
# 能在写最终回复那一刻把它撞满，抛 GraphRecursionError，前端表现是「文字已流出又弹失败」。
# 8 步足够覆盖正常的多工具任务（查 + 改 + 回查约 3~4 步），留给空转的余量不超过一条任务的量。
_TASK_STEP_LIMIT = 8


def _ai_turns_in_current_task(task_messages: List[BaseMessage]) -> int:
    """数本条任务里执行模型已经产出的 AI 轮数。

    task_messages 结构是 [system(任务清单快照), human(任务目标), ai, tool, ai, ...]；
    assemble 每装配一条新任务都会再追加一个 human，所以只看最后一个 human 之后的部分。
    """
    last_human = 0
    for i, message in enumerate(task_messages):
        if isinstance(message, HumanMessage):
            last_human = i
    return sum(1 for message in task_messages[last_human:] if isinstance(message, AIMessage))


async def llm_node(state: State, config: RunnableConfig) -> Dict:
    """
    调用带工具的执行模型，跑一个任务步。

    只把 task_messages（临时任务记忆）喂给模型，不读主 messages ——
    任务执行层看不到原始闲聊，结论也不会混进给用户看的历史。

    走向由 graph.py 的 route_after_llm 条件边按本节点写回的 AIMessage 判断：
    - 带 tool_calls → approval_gate → run_tool → 回到本节点
    - 不带 tool_calls → check_step（本任务收尾，推进队列）

    Args:
        state: 图状态，只读 task_messages。
        config: 运行时配置，这里只取 configurable.enabled_plugins，
            决定本次绑给模型的工具集（内置工具 + 已启用插件的服务工具）。

    Returns:
        dict: {"task_messages": [...原消息, 本轮 AIMessage]}。task_messages 无 reducer，
        必须整表覆盖；不走 Command，分支由条件边决定。
    """
    # 插件集合来自网关注入的请求头，由服务层写进 configurable；
    # 缺失时为空串，此时只绑定内置工具（fail-closed：宁可少一个插件）
    enabled_plugins = (config.get("configurable") or {}).get("enabled_plugins", "")
    configurable = config.get("configurable", {})
    conversation_id = configurable.get("conversation_id") or configurable.get("thread_id")

    interrupted = await _check_interrupt_graph(conversation_id)
    if interrupted:
        return Command(update={"interrupted": True}, goto="interrupt_graph_node")

    # 止损：本条任务已经反复跑了很多步还没收尾，再转下去只会把 recursion_limit 耗在空转上。
    # 这里不再调模型，直接补一条无 tool_calls 的说明，交给 route_after_llm → check_step 正常收口：
    # 任务会被置 done、result 写这句说明，队列继续或进 finalize，用户看到的是「没做成 + 原因」
    # 而不是一句「对话执行失败」。
    if _ai_turns_in_current_task(state.task_messages) >= _TASK_STEP_LIMIT:
        logger.warning(
            "任务 %s 已执行 %d 步仍未收尾，触发步数止损",
            state.running_task_id, _TASK_STEP_LIMIT,
        )
        return {
            "task_messages": [
                *state.task_messages,
                AIMessage(
                    content="这条我试了几轮还是没定下来，先停在这里。"
                            "你把要办的事说得再具体一点（比如时间、对象），我接着做。"
                ),
            ]
        }

    response = None
    chat_llm_with_tools = ChatLlmWithToolsManager.get_chat_llm_with_tools(enabled_plugins)
    async for chunk in chat_llm_with_tools.astream(state.task_messages):
        # 这边的AIMessage对象相加等价于content拼接
        response = chunk if response is None else response + chunk

    if response is None:
        # 流式一个 chunk 都没拿到：补一条空 AI 消息，避免后面拿 messages[-1] 时取到人类消息
        response = AIMessage(content="")
    task_messages = [*state.task_messages, response]

    return {
        "task_messages": task_messages,
    }


async def generate_task_bind_id(state: State) -> dict:
    """为本轮对话生成任务绑定 UUID，写进 State.task_bind_id。

    位置：紧跟 save_human_session_memory 之后、gate 之前，即入口落库完成后、
    任何分支判断之前。这样三条路径（违规 / 纯聊天 / 任务）都带着同一个 UUID：
    - save_ai 落 AI 消息时把它写进 chat_message.task_bind_id（仅 assistant 行有值）；
    - planner 建任务时把它写进 agent_task.task_bind_id。

    两者相等即表示「这条任务由这条 AI 回复那一轮产生」，从而实现任务绑到对话而非会话。
    每轮生成一次（uuid4），一轮内所有任务共用一个值；不同轮次互不串。

    顺带复位 `interrupted`：中断标记是「本轮」的瞬时状态，但它是 State 里的普通字段，
    会随 checkpoint 一直留着。只在中断时置 True、从不清零，上一轮中断过之后，
    这个会话后面每一轮都会在 route_after_gate 收到 True 而直接 END ——
    不进 context_build、不进 responder、一个字的文本都不产生，也不落库，
    表现就是「发消息没回复、刷新后回复也没了」。复位点只能放在这里：
    它在任何分支判断之前，而中断发生在本轮其间（Command 会把 True 写回来）不受影响。

    零副作用：只生成一个 UUID 字符串写进 State，不读库、不调模型、不改 messages。

    :param state: 当前图状态，只读不需要；签名符合节点约定
    :return: {"task_bind_id": "<uuid4 字符串>", "interrupted": False}
    """
    task_bind_id = str(uuid.uuid4())
    logger.info("本轮任务绑定 UUID 生成：%s", task_bind_id)
    return {"task_bind_id": task_bind_id, "interrupted": False}


# 关怀能力归属的插件 key。判定「这位用户此刻能不能发关怀提醒」要同时满足两件事：
# 他被启用了 health 插件，且代码里确实有这个插件的工具（PLUGIN_TOOLS）。
# 只满足前者会出现「提示词说有、实际没绑工具」，模型答应下来却发不出去。
CARE_PLUGIN_KEY = "health"


def care_available(enabled_plugins: Any) -> bool:
    """
    这位用户此刻是否真的能发关怀提醒（健康插件的关怀工具对他是否可用）。

    gate 与 planner 都用它：gate 据此决定「强关怀信号要不要判 2」，
    planner 据此决定「要不要多排一条发关怀提醒」。
    两处共用同一个函数，避免出现「gate 认为能发、planner 认为不能」的错位。

    :param enabled_plugins: 插件集合，或网关注入的逗号分隔原始串
    :return: True 表示关怀工具确实能绑给这位用户
    """
    return CARE_PLUGIN_KEY in PLUGIN_TOOLS and is_plugin_enabled(CARE_PLUGIN_KEY, enabled_plugins)


async def load_plugin_context(state: State, config: RunnableConfig) -> Dict:
    """
    把「这位用户启用了哪些插件」和「这些插件能办什么」装配进 State，供后面的节点直接读。

    位置：generate_task_bind_id 之后、gate 之前。gate 与 planner 都是自己拼 system message，
    拿不到 configurable，所以插件信息必须先进 State，它们才用得上；
    context_build 也从这里取，不必自己回源账户服务。

    一轮一次：plugin_board 内部有 60 秒缓存，热路径上只是一次内存查表，不额外调接口。

    降级：账户服务取不到说明书时 render_plugin_board 会返回空串（或沿用旧缓存），
    这里再兜一层异常，保证「插件信息取不到」永远不阻断对话——最差退化成不带插件板块。

    Args:
        state: 图状态，本节点只读，不改 messages。
        config: 运行时配置，取 configurable.enabled_plugins（网关注入的 LifeMind-User-Plugins）。

    Returns:
        dict: {"enabled_plugins": 原始逗号串, "plugin_board": 渲染好的说明书文本,
               "kb_context": 本会话知识库的文件清单（没有就是空串）}
    """
    configurable = config.get("configurable") or {}
    enabled_plugins = configurable.get("enabled_plugins", "") or ""
    try:
        plugin_board = await render_plugin_board(enabled_plugins)
    except Exception as e:  # 说明书是增强信息，取不到也要让对话继续
        logger.warning("插件能力说明书渲染失败，本轮不带插件板块：%s: %s", type(e).__name__, e)
        plugin_board = ""

    # 知识库同样是「能力说明书」的一部分：它决定 gate 要不要把「问文档内容」判成任务、
    # planner 要不要排一条检索任务、执行层要不要走 search_knowledge_base。
    # 与插件板块一次装配、共享给下游，避免三个节点各查一次库。
    kb_context = ""
    user_id = configurable.get("user_id")
    conversation_id = configurable.get("conversation_id") or configurable.get("thread_id")
    if user_id not in (None, "") and conversation_id is not None:
        try:
            kb_context = await kb_context_text(user_id, conversation_id)
        except Exception as e:  # 知识库是增强能力，取不到时本轮就当没有
            logger.warning("知识库上下文装配失败，本轮不带知识库判据：%s: %s", type(e).__name__, e)
            kb_context = ""

    logger.info("本轮插件上下文装配完成：plugins=%r 板块%d字 知识库=%s",
                enabled_plugins, len(plugin_board), "有" if kb_context else "无")
    return {
        "enabled_plugins": enabled_plugins,
        "plugin_board": plugin_board,
        "kb_context": kb_context,
    }


async def save_human_session_memory(state: State, config: RunnableConfig) -> dict:
    """
    保存本轮用户消息到 MySQL + Milvus。

    位置：START 之后、任何 LLM 调用之前。先落库再回答，保证「用户说了什么」不会因为
    后续节点抛异常而丢失。

    Args:
        state: 图状态，messages 里应含本轮 HumanMessage。
        config: 运行时配置，需带 configurable.user_id 与 conversation_id/thread_id。

    Returns:
        dict: 空更新，本节点只做外部写入，不改状态。

    Note:
        MySQL 先 flush 拿 id、Milvus 写完才 commit；任一步失败会回滚 MySQL 并把异常抛给全局处理器，
        即「这一轮要么两条库都写成功，要么都不写」。
    """
    return await _save_session_memory(state, config, role="user", message_type=HumanMessage)


async def save_ai_session_memory(state: State, config: RunnableConfig) -> dict:
    """
    保存本轮 AI 回复到 MySQL + Milvus。

    位置：llm_node 给出无工具调用的回复之后（工具轮次走 run_tool 回到 llm_node，只存最终答复）。

    Args:
        state: 图状态，messages 里应含本轮 AIMessage。
        config: 运行时配置，需带 configurable.user_id 与 conversation_id/thread_id。

    Returns:
        dict: 空更新，本节点只做外部写入，不改状态。

    Note:
        与 save_human_session_memory 共用同一套写入实现和同一个会话集合，
        role 字段区分 user / assistant，检索时才能按角色过滤（例如只召回用户自己的话）。
    """
    return await _save_session_memory(state, config, role="assistant", message_type=AIMessage)

async def run_tool(state: State, config: RunnableConfig) -> Dict:
    """
    执行上一轮模型给出的工具调用，把每个结果包成 ToolMessage 回填到 task_messages。

    位置：llm_node 判断有 tool_calls 时 goto 到这里，执行完再回到 llm_node，
    所以工具轮次可以连续多轮，直到模型不再要求调用工具为止。

    分发方式：只有两个内置工具需要特判，其余一律查表（service_catalog.find_tool）。
    - save_user_memory：有 edit 语义（用户可以把内容改掉再存），参数不能原样透传；
    - update_tasks：要把 State 注入进去，且改完得重渲染任务清单那条系统消息；
    - 其余（内置只读工具 + 服务插件工具）：同一套模板——查实现 → 复核插件 → 看审批 → 执行。

    为什么不给每个服务工具写一个 elif：服务工具是插件，接一个新组件就要加一批分支，
    if/elif 会让这个节点每接一个服务就长一截。更糟的是漏写一个分支的表现是
    「模型调了但只回一句『工具库中并没有你想调用的工具』」，从日志里看不出是漏了代码。

    Args:
        state: 图状态，task_messages 的最后一条必须是带 tool_calls 的 AIMessage。
        config: 运行时配置，原样转交给工具。必须传，否则工具取不到 configurable.user_id，
                只会静默返回「未取到当前用户身份」，不报错也不落库。

    Returns:
        dict: {"task_messages": [...原消息, ToolMessage, ...]}，每个 tool_call 一条，
        顺序与调用顺序一致。写 task_messages 而非主 messages（后者是给用户看的历史）。

    Note:
        1. 敏感工具必须先由 approval_gate 写好审批结果；这里读不到 approve 就跳过。
           缺省按「拒绝」处理而不是「放行」：漏一次确认只是让用户重说一遍，
           漏一次拦截就是模型擅自删掉了用户的日程。
        2. 服务工具的插件在这里复查一次：绑定是在请求开始时算的，一轮任务跑很久，
           中途用户停用了插件，不复查就会继续操作下去。
        3. 工具抛出的非预期异常在这里兜住并回填提示，不让单个工具崩掉整轮任务；
           可预期的失败（下游 4xx、服务连不上）已在工具内部转成中文文案。
        4. 已知隐患：approval_gate 的 interrupt 在 for 循环里，resume 会从节点开头重放，
           一次返回多个 tool_call 时，前面已执行的工具会被重复执行。
    """
    # 任务流水只进 task_messages（llm_node 把带 tool_calls 的 AIMessage 写在这里），
    # 不能读主 messages —— 那是给用户看的历史，两处不是同一个列表
    task_list = state.task_list
    task_messages = state.task_messages
    last_message = state.task_messages[-1] if state.task_messages else None
    last_ai_message = last_message if isinstance(last_message, AIMessage) else None
    tool_approval = state.tool_approval
    enabled_plugins = config.get("configurable", {}).get("enabled_plugins", "")
    messages = []

    # 当前任务目标：插件工具用它补齐模型漏填的可选参数（例如日程工具从「提前半小时提醒」
    # 里解析出 remind_offsets，模型稳定不填这个参数）。编排层只负责把上下文递下去，
    # 怎么用由插件自己决定——这里不出现任何具体插件的知识。
    #
    # 原话也要一起递：planner 生成的 goal 是概括（「把 10:45 的项目进度会议提醒记进日程」），
    # 会把「提前半小时」这类约束揉掉，只从 goal 里解析就会漏。用户原话才是权威口径，
    # 插件拿它当第一来源，goal 作退路。
    task_goal = next(
        (task.goal for task in task_list
         if task.id == state.running_task_id and task.goal),
        "",
    )
    user_input = next(
        (m.content for m in reversed(state.messages)
         if isinstance(m, HumanMessage) and isinstance(m.content, str) and m.content.strip()),
        "",
    )
    injected: dict = {}
    if task_goal:
        injected["current_task_goal"] = task_goal
    if user_input:
        injected["current_user_input"] = user_input
    tool_config = config
    if injected:
        tool_config = {
            **config,
            "configurable": {**(config.get("configurable") or {}), **injected},
        }

    if not last_ai_message:
        logger.info("工具运行节点获取到的最后一条消息对象不为AI发的消息")
        return {}

    tool_calls = last_ai_message.tool_calls
    for tool_call in tool_calls:
        tool_id = tool_call.get("id")
        tool_name = tool_call.get("name")
        tool_args = tool_call.get("args") or {}

        # ==============================================================================
        # 内置工具一：保存用户级记忆。多一种 edit 选择，参数不能原样透传
        if tool_name == "save_user_memory":
            decision = tool_approval.get(str(tool_id))

            if decision == "approve":
                result = await save_user_memory.ainvoke(tool_args, config=config)
            elif decision == "reject":
                result = "用户拒绝将该内容添加进用户级记忆"
            elif isinstance(decision, str) and decision.startswith("edit:"):
                result = await save_user_memory.ainvoke(
                    {"content": decision.split(":", 1)[1]},
                    config=config,
                )
            else:
                result = "用户的工具调用认证异常，不符合规范"

            messages.append(ToolMessage(tool_call_id=tool_id, content=result))
            continue

        # ==============================================================================
        # 内置工具二：任务清单。state 是 InjectedToolArg，模型看不到也不用传，
        # 必须放进 input dict 显式注入；用 kwargs 传 state= 不会生效
        if tool_name == "update_tasks":
            task_list = await update_tasks.ainvoke(
                {**tool_args, "state": state},
                config=config,
            )
            system_info = await _render_task_system_message(task_list, state.kb_context)
            task_messages[0] = system_info
            messages.append(ToolMessage(tool_call_id=tool_id, content="已更新任务列表"))
            continue

        # ==============================================================================
        # 其余工具：内置只读/删除记忆工具与服务插件工具共用这一条路径
        tool = find_tool(tool_name)
        if tool is None:
            messages.append(ToolMessage(tool_call_id=tool_id, content="工具库中并没有你想调用的工具"))
            continue

        # 服务工具属于某个插件：本次请求没启用就不执行。正常情况下它不会被绑定给模型，
        # 这里兜的是「绑定之后用户又停用了」以及模型凭记忆调出旧工具名两种情况
        plugin_key = plugin_of_tool(tool_name)
        if plugin_key is not None and not is_plugin_enabled(plugin_key, enabled_plugins):
            logger.warning("工具 %s 所属插件 %s 未启用，跳过执行", tool_name, plugin_key)
            messages.append(ToolMessage(
                tool_call_id=tool_id,
                content=f"当前用户没有启用「{plugin_key}」插件，这个操作没有执行。",
            ))
            continue

        # 敏感工具必须拿到明确的 approve；reject 与「压根没审批记录」都算拒绝
        if is_sensitive_tool(tool_name):
            decision = tool_approval.get(str(tool_id))
            if decision != "approve":
                messages.append(ToolMessage(
                    tool_call_id=tool_id,
                    content="用户拒绝执行该操作。" if decision == "reject" else "这个操作没有获得用户确认，已跳过。",
                ))
                continue

        try:
            result = await tool.ainvoke(tool_args, config=tool_config)
        except Exception:
            logger.error("工具执行出现非预期异常：tool=%s", tool_name, exc_info=True)
            messages.append(ToolMessage(
                tool_call_id=tool_id,
                content=f"执行「{tool_name}」时出错了，请换个方式再试。",
            ))
            continue

        messages.append(ToolMessage(
            tool_call_id=tool_id,
            content=result if isinstance(result, str) else str(result),
        ))

    # ToolMessage 必须回写 task_messages：下一轮 llm_node 读它才能看到工具结果；
    # 写进主 messages 会污染给用户看的历史。task_messages 无 reducer，整表覆盖
    return {
        "task_messages": [*task_messages, *messages],
        "task_list": task_list,
    }

# gate 只喂最近几轮：判据真正依赖的只有「上一轮省略的是什么」和「此前说过别调工具」。
# 关掉思考后的小模型对上下文长度很敏感——实测把整段历史喂进去时，「你能为我做什么」
# 「现在几点了」会被判成 2（任务），砍到最近 4 条后 10/10 全对、平均 0.57s。
# 历史里还混着终态节点直接写的固定话术（无任务 / 中断 / 违规），它们读起来像对话内容，
# 却会让 gate 把上下文当成「正在办事」或「已经聊崩」，一并过滤掉。
GATE_MAX_MESSAGES = 4
GATE_MAX_TOKENS = 1400  # 兜底：单条消息特别长时再按 token 从后往前收一次

# 节点直接写进主 messages 的固定话术：不是用户说的话，也不该参与意图判断。
# 前两项来自 prompts，第三项是 util.any_to_str 里「一条任务都没有」时的兜底文案。
_GATE_NOISE = frozenset({
    "（本次没有任务）",
    INTERRUPT_REPLY.strip(),
    VIOLATION_REPLY.strip(),
})


def _gate_is_noise(message: BaseMessage) -> bool:
    """空回复或节点固定话术：不属于真实对话内容。"""
    text = str(getattr(message, "content", "") or "").strip()
    return not text or text in _GATE_NOISE


def _gate_history(messages: List[BaseMessage]) -> List[BaseMessage]:
    """取给 gate 用的历史子集，绝不修改 state.messages。

    只保留首条 SystemMessage（人设 / 插件板块 / 用户记忆，判据要靠它知道有哪些能力）
    加上最近 GATE_MAX_MESSAGES 条真实对话，固定话术与空回复先滤掉。
    单条消息特别长超出预算时，再用 trim_messages 从后往前收一次；无论如何本轮最后一条一定在。

    :param messages: State 里的主对话历史
    :return: 给 gate 的浅拷贝子集（消息对象本身不复制、不修改）
    """
    if not messages:
        return []

    head = messages[:1] if isinstance(messages[0], SystemMessage) else []
    body = [m for m in messages[len(head):] if not _gate_is_noise(m)]
    # 全被滤光（例如历史里只剩一条中断话术）：退回原始末条，别给 gate 送空历史
    kept = [*head, *body[-GATE_MAX_MESSAGES:]] if body else [*head, messages[-1]]

    overhead = count_tokens_approximately([SystemMessage(content=GATE_SYSTEM_PROMPT)])
    if count_tokens_approximately(kept) + overhead <= GATE_MAX_TOKENS:
        return kept

    try:
        trimmed = trim_messages(
            kept,
            max_tokens=max(GATE_MAX_TOKENS - overhead, 200),
            strategy="last",
            token_counter=count_tokens_approximately,
            include_system=True,
            start_on="human",
            allow_partial=False,
        )
        if trimmed and trimmed[-1] is kept[-1]:
            return trimmed
    except (ValueError, TypeError) as exc:
        logger.warning("gate 历史裁剪失败，退回最近两条：%s", exc)

    return kept[-2:]


# planner 的历史条数：把最近 PLANNER_MAX_MESSAGES 条真实对话折成一段「背景文字」塞进 system，
# 消息列表里只留本轮一条用户消息（见 _planner_background）。
#
# 为什么不是把历史当「对话轮次」直接传（2026-12-04 实测结论，推翻此前两次判断）：
#   ① 不是条数问题。曾以为「6 条必崩」，实测崩溃跟条数无关——真实触发是历史语义把模型拖成
#      「接着回话」，它输出散文/诗而不是 JSON，PlannerOutput 报 Invalid JSON。会话 40（整段
#      拒答史）1/2/3 条照样崩；剔掉 finalize 的清单文本也崩；正常聊天史 4/6/8 条全不崩。
#   ② 真正的病是「旧请求被重新规划」：历史作为对话轮传进去时，模型会把上一轮的「写一首诗」
#      「搜新闻」当成本轮任务一起输出（4 条起就出现），后果是重复建日程、重复写备忘。
#      这条靠提示词禁不掉（实测加了约束仍 2/10 污染），只能从输入结构上消除。
#   ③ 折叠成背景文字后实测：4/8/12/16/20/24/32/48 条全部 0 污染、0 崩溃，延迟 0.6~1.3s
#      与条数无关（折前 4 条 40% 崩、6 条 27%）。指代深度随条数变准：-4 位只能说「宠物打疫苗」，
#      -12 位能精确到「猫豆豆」。故取 16（8 轮问答、约 3k 字输入），再往上只增 token 不见收益。
PLANNER_MAX_MESSAGES = 16
PLANNER_BACKGROUND_MAX_CHARS = 120


def _planner_background(messages: List[BaseMessage]) -> str:
    """把最近若干条真实对话折成一段背景文字，给 planner 当 system 附件（不占对话轮次）。

    只取本轮之前的历史（末条是本轮用户消息，会单独传，不折进来）；滤掉节点写的固定话术
    与空回复；每条截断到 PLANNER_BACKGROUND_MAX_CHARS，避免单条长回复挤掉别的消息。
    不保留首条 SystemMessage——planner 的判据全在 planner_system 里，人设 / 插件清单 /
    长期记忆对它无用，带上反而可能把记忆里的旧事实写进 goal。
    没有可用历史时返回空串，调用方据此跳过背景段。
    """
    body = [
        m for m in messages
        if not isinstance(m, SystemMessage) and not _gate_is_noise(m)
    ]
    if len(body) <= 1:
        return ""

    lines: List[str] = []
    # [:-1] 去掉本轮用户消息；往前最多取 PLANNER_MAX_MESSAGES 条
    for message in body[-(PLANNER_MAX_MESSAGES + 1):-1]:
        text = str(getattr(message, "content", "") or "").strip().replace("\n", " ")
        if not text:
            continue
        if len(text) > PLANNER_BACKGROUND_MAX_CHARS:
            text = text[:PLANNER_BACKGROUND_MAX_CHARS] + "…"
        who = "用户" if isinstance(message, HumanMessage) else "你"
        lines.append(f"{who}：{text}")
    return "\n".join(lines)


async def _gate_confirm_violation(gate_llm, gate_messages: list) -> bool:
    """判 0 之后的复核：再判一次，只有仍然是 0 才算真违禁。

    为什么需要这一步：0 类会直接终止整轮、不给任何解释，是所有误判里代价最高的一种，
    而它的判据只落在小模型一次输出上。实测（2026-12-04，本地 qwen2.5:3b，temperature=0）
    同一段正常日程消息跑 16 次有 1 次输出 0（约 6%）；落库统计更能说明问题——全库
    VIOLATION_REPLY 共 3 条，3/3 全是误伤（「提醒我下午5点有个会」「今天有点累，陪我聊两句」
    「明天10点到12点…」），真违禁 0 次。温度置 0 也压不住结构化输出的这种抖动。
    违禁是「两次都说是」才拦：漏拦的风险交给下游——真违禁的请求即使被当纯对话，
    也不会动用工具、不会改数据；反过来误拦一次，用户就整轮被拒且无从申诉。

    :param gate_llm: 已带结构化输出的 gate 模型（与主判定同一个实例）
    :param gate_messages: 与主判定完全相同的输入，保证两次是在同一份材料上判
    :return: True 表示复核仍判 0（确认为违禁）；False 表示不确认违禁
    """
    try:
        again = await gate_llm.ainvoke(gate_messages)
    except Exception as e:
        # 复核调用失败一律按「不是违禁」处理，与下面的失败降级保持同一条原则：宁可当普通聊天
        logger.warning("gate 违禁复核调用异常，按纯对话处理：%s: %s",
                       type(e).__name__, str(e).splitlines()[0][:120])
        return False
    return getattr(again, "type", None) == 0


async def gate(state: State, config: RunnableConfig) -> Dict:
    """意图分流：把本轮用户原话交给 gate 模型做三分类，只写 type 字段。

    判据（0违规 / 1纯对话 / 2任务）在 prompts.GATE_SYSTEM_PROMPT 里，作为 system message 传入；
    GateOutput 的字段描述只声明取值含义（判据塞进 schema 时 8B 模型不读，实测搜索类会全判成纯对话）。
    历史经 _gate_history 只取最近几轮（并滤掉节点写的固定话术）后才传进来：
    只影响本节点的输入，state.messages 仍是全量，下游 context_build / responder 不受影响。
    本节点用 with_structured_output 拿实例、取 out.type，不做任何分流判断 ——
    分流是 graph.py 里 route_after_gate 条件边的事。零副作用，不写库、不改 messages。

    容错：deepseek-r1:8b 偶发返回空串（推理 token 耗尽或格式抖动），
    with_structured_output 的 Pydantic 解析会抛 OutputParserException，
    不兜底就会让整轮对话失败。这里重试 3 次；仍失败降级为「纯对话」(type=1)，
    走正常聊天回复、不判违规也不动工具，保证用户至少能收到一条回复。
    另外 0 类额外做一次复核（_gate_confirm_violation）：小模型对正常消息偶发判 0，
    而 0 是唯一会直接终止整轮的分类，必须两次一致才采信。
    """
    configurable = config.get("configurable", {})
    conversation_id = configurable.get("conversation_id") or configurable.get("thread_id")

    interrupted = await _check_interrupt_graph(conversation_id)
    if interrupted:
        return Command(update={"interrupted": True}, goto="interrupt_graph_node")

    gate_llm = GateLlmManager.get_gate_llm()
    # 判据走 system message：写在 GateOutput 的 Field(description) 里 8B 模型基本不读。
    # langchain_core 1.x 起 ainvoke 只接受 PromptValue / str / list[BaseMessage]，
    # 单个 BaseMessage 会抛 ValueError（Invalid input type），所以统一包成 list。
    #
    # 关怀判据按能力开关整段追加：没启用健康插件时它根本不在 system 里。
    # 不用「未启用时不要判 2」这种否定句——实测小模型不遵守，照样判 2，
    # 然后拖进任务链白等二十几秒，最后还没有工具可调（见 prompts.GATE_CARE_PROMPT 注释）。
    gate_system = GATE_SYSTEM_PROMPT
    if care_available(state.enabled_plugins):
        gate_system += GATE_CARE_PROMPT
    # 知识库判据同样按「有没有」整段拼：没传过资料的会话，这段不存在，
    # 也就不会出现「用户问文档内容被判成任务、执行层却没有工具」的错位
    if state.kb_context:
        gate_system += GATE_KB_PROMPT.format(kb=state.kb_context)
    gate_messages = [
        SystemMessage(content=gate_system),
        *_gate_history(state.messages),
    ]
    for attempt in range(1, 4):
        try:
            output = await gate_llm.ainvoke(gate_messages)
            chat_type = getattr(output, "type", None)
            if chat_type in (0, 1, 2):
                # 0 类先复核：两次都判 0 才算违禁。只有判 0 的轮次多付一次调用，
                # 正常轮次零开销；复核给出 1/2（模型自己摇摆）时按 1 走——
                # 既不误拒用户，也不让它借这次摇摆去动数据。
                if chat_type == 0 and not await _gate_confirm_violation(gate_llm, gate_messages):
                    logger.warning("gate 首次判 0、复核未确认违禁，降级为纯对话(type=1)")
                    return {"type": 1}
                return {"type": chat_type}
            logger.warning("gate 返回非法 type：%r，重试 %d/3", getattr(output, "type", None), attempt)
        except OutputParserException as e:
            logger.warning("gate 输出解析失败（%d/3）：%s", attempt, str(e).splitlines()[0][:160])
        except Exception as e:  # 模型瞬断/超时等，同样先重试再降级
            logger.warning("gate 调用异常（%d/3）：%s: %s", attempt, type(e).__name__,
                           str(e).splitlines()[0][:160])
        if attempt < 3:
            await asyncio.sleep(0.3 * attempt)

    # 三次都拿不到合法分类：宁可当普通聊天，也不能让整轮请求报错或误判违规/误动工具
    logger.error("gate 连续 3 次失败，降级为纯对话(type=1)")
    return {"type": 1}

async def violation_reply(state: State) -> Dict:
    """违规轮次的回复：写死 VIOLATION_REPLY，不调模型、不复述违规原因。

    只往主 messages 追加一条 AIMessage，随后直接走 save_ai 落库；
    不进记忆装配和任务分支，因此不会产生会话召回或任务记录。
    """
    return {
        "messages": AIMessage(content=VIOLATION_REPLY)
    }

# 北京时间不用另做时区换算：agent 与用户在同一台机器上部署，进程本地时间就是用户看到的时间。
# 若以后 cross-region 部署，这里换成 zoneinfo 的固定时区即可，别在模板里硬写「北京时间」。
_WEEKDAY_TEXT = "一二三四五六日"


def _now_text() -> str:
    """渲染给系统提示词看的「当前时间」文本，如 `2026-11-29 09:40 周日`。

    每轮现算，不缓存、不进 State：时间会随会话推进变化，
    缓存进 checkpoint 会让下一次续聊拿到上一轮的时间。
    """
    now = datetime.datetime.now()
    return f"{now:%Y-%m-%d %H:%M} 周{_WEEKDAY_TEXT[now.weekday()]}"


async def context_build(state: State) -> Dict:
    """把用户级记忆、插件能力、当前时间渲染进唯一那条 SystemMessage。

    三段来源不同但必须拼在同一条 system 里（模型只认这一条）：
    - {plugins}：load_plugin_context 已渲染好的 plugin_board，直接取 State；
    - {memories}：relevant_user_memories 节点写入的长期记忆；
    - {now}：本节点现算，不缓存（缓进 checkpoint 会让下一轮拿到上一轮的时间）。
    沿用原 SystemMessage 的 id 覆盖而非追加，保证全局恒一条 system
    （add_messages 按 id 合并，id 变了会多出第二条）。

    插件板块不再由本节点回源账户服务：gate 之前已经装配过一次，
    一条链路只拉一次，gate / planner / 这里共用同一份文本。
    取不到时该段为空，对话照常（见 load_plugin_context 与 plugin_board 的降级策略）。

    是否纯对话不在这里判断 —— 那是 graph.py 里 route_after_context 条件边的职责，
    按 state.type 分 responder（1）或 planner（2）。本节点不碰 messages 里的其他消息。
    """
    relevant_user_memories = state.relevant_user_memories

    # 插件板块由 load_plugin_context 在 gate 之前装配进 State，这里直接用，
    # 不再每轮回源账户服务：一条链路只拉一次，gate / planner / 这里共用同一份文本。
    plugins = state.plugin_board

    system_message = state.messages[0]

    # ainvoke 是异步的，必须 await；返回 StringPromptValue，要 .to_string() 才是 str
    system_prompt = await SYSTEM_PROMPT_TEMPLATE.ainvoke(
        {
            "now": _now_text(),
            "plugins": plugins,
            "memories": relevant_user_memories,
        }
    )

    new_system_message = SystemMessage(
        content=system_prompt.to_string(),
        id=system_message.id
    )

    return {
        "messages": [new_system_message]
    }

async def assemble(state: State) -> Dict:
    """从任务清单里挑下一条 pending 任务，置为 running 并装成执行模型的输入。

    双写：MySQL 先改 status 并 commit，再改 State 里的 TaskItem，最后把任务目标作为
    HumanMessage 追加进 task_messages（只放临时记忆，不进主 messages）。
    running_task_id 记下当前任务 id，供 check_step 收尾时定位。

    每装配一步都会用最新 tasks 重渲染 task_messages 第一条 SystemMessage（热更新任务清单），
    其余执行流水保留：模型每步都看得到未完成任务及其 id、已完成任务的结论。

    task_list 是普通 List 无 reducer，这里原地改对象后整表返回；找不到库行或没有 pending
    任务时返回 {}，不会破坏现有状态。
    """
    tasks = state.task_list
    async with session_scope() as db:
        for i,task in enumerate(tasks):
            if task.status == "pending":

                query = Select(AgentTaskEntity).where(AgentTaskEntity.id == task.id)
                db_task = (await db.execute(query)).scalar_one_or_none()

                if not db_task:
                    logger.error(f"数据库中没有id为${task.id}的任务")
                    # 装配不到任务却空手返回，route_after_assemble 只能靠 running_task_id
                    # 判断「有没有真的装配上」；这里显式清掉，避免残留上一条任务的 id
                    # 让守卫以为装配成功、把旧目标喂给执行模型。
                    return {"running_task_id": None, "task_messages": []}

                db_task.status = "running"
                await db.commit()

                tasks[i].status = "running"

                # 热更新第一条系统消息：用刚改过的 tasks（本条已是 running）重渲染任务清单，
                # 让执行模型每步都看到最新的未完成/已完成分组和各自 id；其余执行流水原样保留。
                # task_messages 无 reducer，整表覆盖；state.task_messages 为空时 rest 为空。
                rest = state.task_messages[1:] if state.task_messages else []
                system_message = await _render_task_system_message(tasks, state.kb_context)
                task_messages = [system_message, *rest, HumanMessage(
                    content=task.goal,
                )]

                return {
                    "task_list": tasks,
                    "task_messages": task_messages,
                    "running_task_id": task.id,
                }

    logger.warning("任务已全部结束")
    # 同上：没有 pending 可装配，清掉 running_task_id，让条件边判定为「没装配上」。
    return {"running_task_id": None, "task_messages": []}

async def planner(state: State,config: RunnableConfig) -> Dict:
    """按用户原话规划任务清单，落库后写进 State 并初始化任务临时记忆。

    PlannerOutput 的口径是「输出完整清单、整表覆盖」，一条 goal 一行；本节点只负责
    把每条 goal 插成 agent_task 的 pending 行（conversation_id 作会话归属，
    task_bind_id 绑到本轮 AI 回复那条对话），refresh 拿到自增 id 后另建纯数据 TaskItem
    —— ORM 实体不进 State。

    task_bind_id 来自入口 generate_task_bind_id 写进 State 的本轮 UUID，与随后 save_ai
    落库的那条 AI 消息共用同一个值，据此把任务绑到具体对话而不只是会话。

    落库成功后把 State.task_list 整表返回（planning 会重建整张表，不追加到旧表），
    task_messages 重置为一条渲染好任务清单的 TASK_EXECUTION_SYSTEM_PROMPT 系统消息，
    后续执行只读这份临时记忆；清单由 assemble 每步热更新。
    """
    configurable = config.get("configurable", {})
    conversation_id = configurable.get("conversation_id") or configurable.get("thread_id")
    task_bind_id = state.task_bind_id
    task_list = state.task_list

    interrupted = await _check_interrupt_graph(conversation_id)
    if interrupted:
        return Command(update={"interrupted": True}, goto="interrupt_graph_node")

    planner_llm = PlannerLlmManager.get_planner_llm()
    # 同 gate：langchain_core 1.x 只接受 list[BaseMessage]，单个消息对象会报错。
    # 判据必须走 system message，塞进 PlannerOutput 的 schema 说明里模型不读
    # （实测会产出英文 snake_case goal、并把没查过的事实编进 goal）。
    # 历史折成一段「背景文字」拼进 system，消息列表里只传本轮一条用户消息：
    # 只喂末条时「你查一下」这类短追问还原不出指代、直接返回空清单，导致任务链被跳过、
    # 落到不绑工具的 responder；但把历史当对话轮直接传，模型又会把旧请求重新规划成本轮任务
    # （重复建日程/重复写备忘），靠提示词禁不掉，只能从输入结构上消除——历史只以背景形式出现，
    # 消息列表里没有可抄的旧请求轮次。详见 _planner_background 上方注释。
    # 当前时间跟着判据一起给：用户说「明天下午三点」时，让 planner 直接把绝对日期写进 goal，
    # 而不是把「明天」原样传下去——执行层是小模型，换算相对时间的能力很弱，容易直接拒做。
    planner_system = (
        f"{PLANNER_SYSTEM_PROMPT}\n\n"
        f"【当前时间】\n现在是 {_now_text()}。\n"
        "目标里出现「今天」「明天」「后天」「下周一」「月底」「半小时后」这类相对时间时，"
        "先按这个时间换算成具体的日期时间，再写进 goal；不要在 goal 里保留「明天」这种相对说法，"
        "也不要为此多建一条「确认今天是几号」的任务。"
    )

    # 插件能力进 planner 的 system：它只看到本轮一条消息，不给能力清单就不知道
    # 「关怀提醒」这种主动动作是允许的，会把强信号当成纯聊天回掉。
    # 这里直接用 load_plugin_context 已渲染好的文本，不再回源账户服务。
    if state.plugin_board:
        planner_system += f"\n\n【这位用户已启用的插件能力】\n{state.plugin_board}\n"

    # 关怀判据同样整段按开关拼：没启用健康时这段不存在，规划器就不会排出一条
    # 「没有工具可执行」的关怀任务（实测会滑向「建一条待办提醒你」，反而弹确认卡）。
    if care_available(state.enabled_plugins):
        planner_system += PLANNER_CARE_PROMPT

    # 知识库判据：只在真的传过资料时给，规划器才知道「问文档内容」要排一条检索任务，
    # 而不是排成「问用户要文件」或凭常识答
    if state.kb_context:
        planner_system += PLANNER_KB_PROMPT.format(kb=state.kb_context)

    background = _planner_background(state.messages)
    if background:
        planner_system += PLANNER_BACKGROUND_TEMPLATE.format(bg=background)

    # 只传本轮一条：末条即用户本轮原话（gate 之前的节点不会追加新消息）。
    # ★ 必须有兜底：gate 有「3 次失败降级纯对话」，planner 原来一次失败就把整轮打死。
    # 实测（2026-12-04，官网 deepseek-flash）历史语义会把模型拖进「接着回话」模式，
    # 它输出散文/诗而不是 JSON，with_structured_output 抛 OutputParserException，
    # 整轮对话直接报错。这里照 gate 的节奏重试 3 次，仍失败则退化为「把用户原话当一条任务」
    # 交给执行层——写操作照样走确认卡，不会静默改数据；比整轮挂掉或空清单后乱答好。
    output = None
    for attempt in range(1, 4):
        try:
            output = await planner_llm.ainvoke(
                [SystemMessage(content=planner_system), state.messages[-1]]
            )
            break
        except Exception as e:  # 解析失败、模型瞬断、返回结构不符，统一重试再降级
            logger.warning("planner 调用/解析失败（%d/3）：%s: %s", attempt, type(e).__name__,
                           str(e).splitlines()[0][:160])
            if attempt < 3:
                await asyncio.sleep(0.3 * attempt)

    # 正常路径取结构化结果；个别场合模型直接吐数组，两种都认，脏值一律过滤。
    goal_list: List[str] = []
    if output is not None:
        raw_tasks = getattr(output, "task_list", None)
        if raw_tasks is None and isinstance(output, list):
            raw_tasks = output
        goal_list = [str(x).strip() for x in (raw_tasks or []) if str(x).strip()]
    else:
        # 三次全废：用用户原话兜底，至少让执行层按原意试一次，而不是整轮无回复
        fallback_goal = _message_text(state.messages[-1]).strip()
        if fallback_goal:
            goal_list = [fallback_goal]
            logger.error("planner 连续 3 次失败，降级为单条任务：%s", fallback_goal[:80])
        else:
            logger.error("planner 连续 3 次失败且用户消息为空，本轮按空清单处理")

    # 添加任务
    async with session_scope() as db:
        for task_content in goal_list:
            try:
                task = AgentTaskEntity(
                    conversation_id=conversation_id,
                    task_bind_id=task_bind_id,
                    goal=task_content,
                    status="pending",
                )
                db.add(task)
                await db.commit()
                await db.refresh(task)

                # ORM 实体只留在 db 会话里；额外创建纯数据对象放进 State 的任务清单
                task_list.append(TaskItem(
                    id=task.id,
                    conversation_id=conversation_id,
                    task_bind_id=task_bind_id,
                    goal=task_content,
                    status="pending",
                ))
            except Exception as e:
                await db.rollback()
                logger.error(e)

    # 初始化任务临时对话记忆。planner 是任务分支入口，这里 state.task_messages 通常是空的
    # （无需保留历史），所以直接以渲染好的系统消息作为第一条即可。旧写法是把静态文案用
    # [*state.task_messages, ...] 追加，现在文案改成带清单的模板，必须经 helper 渲染成 str。
    system_message = await _render_task_system_message(task_list, state.kb_context)
    task_messages = [system_message]

    # 一条任务都没排到：说明这轮不需要任何动作（planner 看过原话后判定无操作可做）。
    # 此时把 type 改判 1，route_after_planner 直接送 responder 出对话回复。
    # 不这么做的后果（2026-12-05 真实发生）：图继续走 assemble → llm_node，
    # 而 assemble 挑不到 pending 任务会 return {}，交给执行模型的 task_messages 里
    # 只剩一条「你正在执行一条已经规划好的任务」的系统消息、没有任何目标，
    # 模型就自己编一个工具调用去凑——一封「身份证放在抽屉第二层」的备忘录确认卡
    # 就这么弹到了用户面前。task_messages 一并清空，不留空清单系统消息。
    if not task_list:
        return {
            "type": 1,
            "task_list": [],
            "task_messages": [],
        }

    return {
        "task_list": task_list,
        "task_messages": task_messages,
    }


def _round_anchor(messages: List[BaseMessage]) -> str:
    """
    给「这一轮对话」算一个指纹，用来判断一张确认卡是不是本轮发出的。

    为什么需要：确认卡是 `interrupt()` 挂起的，恢复时节点会从 checkpoint 原样继续。
    如果这条线程上还挂着几天前没人处理的确认，用户再发一句新消息，图会沿着那个旧
    挂起节点往下跑，旧的 `interrupt()` 重放一遍，卡片带着几天前的参数又弹出来——
    用户点「同意」，删的就是几天前那个对象。2026-12-03 真实发生过（删了 item 126）。

    取「用户消息条数 + 最后一条用户消息的摘要」而不是 messages 全长：
    - 图运行期间 AI 消息、任务流水都在涨，用全长会把合法的确认判成过期；
    - 用户消息只在用户真的说话时变，回溯/新消息都会让它变，旧卡自然失配。

    :param messages: 当前 State 的消息列表
    :return: 形如 "3:1a2b3c4d" 的指纹；没有用户消息时返回 "0"
    """
    humans = [m for m in messages or [] if isinstance(m, HumanMessage)]
    if not humans:
        return "0"
    last = humans[-1]
    content = last.content if isinstance(last.content, str) else str(last.content)
    digest = hashlib.sha1(content.encode("utf-8")).hexdigest()[:8]
    return f"{len(humans)}:{digest}"


def _same_round(resp: Any, anchor: str) -> bool:
    """
    判断恢复值是不是本轮卡片回填的。

    没带 anchor（旧前端、旧卡片、full 权限直接放行的路径）一律视为有效，
    保持兼容；带了就严格比对，失配的说明卡片来自已经翻篇的那一轮。
    """
    if not isinstance(resp, dict):
        return True
    got = resp.get("anchor")
    if not got:
        return True
    return str(got) == anchor


def _describe_tool_call(tool_name: str, tool_args: Dict) -> str:
    """
    为敏感的服务工具调用生成确认文案。

    取工具描述的第一行当动作说明（`@tool` 的 docstring 首句本来就是「这个工具干什么」），
    再附上模型给出的参数，让用户能自己判断要不要同意。参数截断到 300 字：
    确认框是给人看的，长参数只会让用户不看完就点同意。
    """
    tool = find_tool(tool_name)
    summary = "执行服务操作"
    if tool is not None and tool.description:
        first_line = tool.description.strip().splitlines()[0].strip() if tool.description.strip() else ""
        if first_line:
            summary = first_line.rstrip("。")

    args_text = json.dumps(tool_args or {}, ensure_ascii=False)
    if len(args_text) > 300:
        args_text = args_text[:300] + "…"

    return f"是否允许执行「{summary}」？\n参数：{args_text}"


async def approval_gate(state: State, config: RunnableConfig) -> Dict:
    """人工确认环节：敏感工具逐个确认，只读工具直接放行。

    敏感性由 `service_catalog.is_sensitive_tool` 判断，名单不在本节点维护：
    服务工具是插件，把名单写进图节点等于把插件的知识漏进编排层，
    接一个新服务就要改两处（工具定义 + 这里），漏一处就是「新加的写操作不弹确认」。
    口径：服务工具默认敏感，登记在 READONLY_TOOL_NAMES 的免确认；
    健康插件（health）例外，它的工具一律直接执行，见 `is_sensitive_tool`。

    权限：agent_permission=full 的用户完全信任 agent，敏感工具也不弹窗，直接记 approve；
    normal（默认）才逐次确认。取值缺失或未知时按 normal 处理（fail-closed）。

    只处理敏感工具，非敏感工具既不弹窗也不写审批表——run_tool 那边同样不查表，两边口径一致。
    """
    # 与 run_tool 对齐：带 tool_calls 的 AIMessage 在 task_messages，不在主 messages
    last_message = state.task_messages[-1] if state.task_messages else None
    last_ai_message = last_message if isinstance(last_message, AIMessage) else None
    configurable = config.get("configurable", {})
    agent_permission = configurable.get("agent_permission", "normal")
    tool_approval = {}

    # 本轮指纹随卡片一起发出去，恢复时原样带回来比对，见 `_round_anchor`。
    anchor = _round_anchor(state.messages)

    if not last_ai_message:
        logger.info("工具运行节点获取到的最后一条消息对象不为AI发的消息")
        return {}

    tool_calls = last_ai_message.tool_calls
    for tool_call in tool_calls:
        tool_name = tool_call.get("name")
        tool_id = tool_call.get("id")
        tool_args = tool_call.get("args") or {}

        # 只读工具直接放行：查询日程不需要用户点同意，否则每问一句都弹窗
        if not is_sensitive_tool(tool_name):
            continue

        # 完全信任 agent：不弹窗，直接记成 approve 交给 run_tool
        if agent_permission == "full":
            tool_approval[str(tool_id)] = "approve"
            continue

        # ==============================================================================
        # 内置工具：保存用户级记忆。多一个 edit 选项，用户可以先改内容再存
        if tool_name == "save_user_memory":
            user_choice = interrupt({
                "question": f"是否同意将:\n {tool_args["content"]} \n添加进用户级记忆？",
                "options": ["approve", "reject", "edit"],
                "anchor": anchor,
            })

            if not _same_round(user_choice, anchor):
                logger.warning("确认卡已过期（轮次不符），按拒绝处理：tool=%s", tool_name)
                tool_approval[str(tool_id)] = "reject"
                continue

            if user_choice["choice"] in ["approve", "reject"]:
                tool_approval[str(tool_id)] = user_choice["choice"]
            elif user_choice["choice"] == "edit":
                tool_approval[str(tool_id)] = "edit:" + user_choice["edit"]
            else:
                logger.warning("用户的确认信息异常")
                tool_approval[str(tool_id)] = "reject"
            continue

        # ==============================================================================
        # 服务插件工具 + 删除用户记忆：通用确认。不给 edit —— 改参数是「让模型重做一次」的语义，
        # 和「改一句要记住的话」不是一回事，硬做成 edit 只会让用户以为能直接改库
        #
        # details 是执行前只读回查的几行人话（插件按 id 查标题/时间/金额，
        # 删除记忆查将被删掉的原文）：
        # 「删除一条事项 / 条目 143」这种卡片用户没法判断自己批准的是什么，
        # 把要动的对象摆到参数上面，用户才敢点同意。查不到时为空，卡片退回原样。
        if tool_name == "delete_user_memory":
            # 内置工具不走插件回查，但同样要在卡片上摆出「到底删哪几条」
            details = await describe_user_memory_delete(tool_args.get("content", ""), config)
        else:
            details = await describe_tool_target(tool_name, tool_args, config)
        payload = {
            "question": _describe_tool_call(tool_name, tool_args),
            "options": ["approve", "reject"],
            "anchor": anchor,
        }
        if details:
            payload["details"] = [list(row) for row in details]

        user_choice = interrupt(payload)

        if not _same_round(user_choice, anchor):
            logger.warning("确认卡已过期（轮次不符），按拒绝处理：tool=%s args=%s",
                           tool_name, json.dumps(tool_args, ensure_ascii=False)[:200])
            tool_approval[str(tool_id)] = "reject"
            continue

        choice = user_choice.get("choice") if isinstance(user_choice, dict) else None
        if choice in ("approve", "reject"):
            tool_approval[str(tool_id)] = choice
        else:
            logger.warning("服务工具的确认信息异常：tool=%s choice=%s", tool_name, choice)
            tool_approval[str(tool_id)] = "reject"

    return {"tool_approval": tool_approval}


async def check_step(state: State) -> Dict:
    """收尾刚跑完的那条任务，再决定队列是否还有下一条。

    取 running_task_id 定位任务，把 task_messages 最后一条（执行模型的简短结果文本）
    写进 agent_task.result 和 State 的 TaskItem.result，状态置 done —— done 只表示
    「本条执行已结束」，成败都在 result 文本里，不做语义判定、不调模型。

    然后看还有没有 pending：有则 has_tasks=True（条件边回 assemble），否则 False
    （去 finalize）。库里查不到该行时只记日志、跳过写库，但 State 侧照常推进，避免卡队列。

    本条置 done 后会热更新 task_messages 第一条系统消息，把最新的完成态与 result
    渲染进清单快照。这一步不能省：最后一条任务完成后直接去 finalize、不再回 assemble，
    若只靠 assemble 热更新，完成态就永远进不了系统消息。
    """
    over_task_id = state.running_task_id
    task_list = state.task_list
    result = state.task_messages[-1].content

    async with session_scope() as db:
        query = Select(AgentTaskEntity).where(AgentTaskEntity.id == over_task_id)
        db_task = (await db.execute(query)).scalar_one_or_none()

        if not db_task:
            logger.error(f"数据库中没有id为${over_task_id}的任务")
        else:
            db_task.status = "done"
            db_task.result = result
            await db.commit()

    # 先完整更新本条状态，再单独判断队列：不在同一个循环里提前 return，
    # 否则本条排在 pending 之后时 State 侧的 done / result 会被跳过，热更新拿到旧状态。
    for i, task in enumerate(task_list):
        if task.id == over_task_id:
            task_list[i].status = "done"
            task_list[i].result = result

    has_pending = any(
        task.status == "pending" and task.id != over_task_id
        for task in task_list
    )

    # 用刚置好的最新清单热更新第一条系统消息，其余执行流水（含本条结果消息）保留。
    rest = state.task_messages[1:] if state.task_messages else []
    system_message = await _render_task_system_message(task_list, state.kb_context)
    task_messages = [system_message, *rest]

    return {
        "has_tasks": has_pending,
        "task_list": task_list,
        "task_messages": task_messages,
    }

async def finalize(state: State) -> Dict:
    """任务分支收尾：把任务清单压成文本、清空任务态，交给 responder 出最终回复。

    注意（已知待修，用户要求暂不动）：
    - 任务清单被塞成一条 AIMessage 进主 messages，会被 save_ai 当成回复落库展示；
      不过 save_ai 取的是最后一条 AIMessage，responder 的回复排在它后面，实际落库的是回复。
    - has_tasks 重置为 True，与 route_after_step 的「False 才进 finalize」判据语义冲突；
      但 finalize 之后不再回到该条件边，本轮不受影响。
    这里只清 State 里的任务态字段，不动 agent_task 表（结论已由 check_step 落库）。
    """
    tasks = state.task_list
    tasks_result = task_list_to_str(tasks)

    return {
        "messages": AIMessage(content=tasks_result),
        "relevant_user_memories": "",
        "task_list": [],
        "tool_approval": {},
        "task_messages": [],
        "has_tasks": True,
        "running_task_id": None
    }

async def responder(state: State, config: RunnableConfig) -> Dict:
    """ai对话节点"""
    configurable = config.get("configurable", {})
    conversation_id = configurable.get("conversation_id") or configurable.get("thread_id")

    # 纯对话路径（context_build → responder）不经过 planner / llm_node，
    # 这里是它唯一的入口检查点：用户在等首字时点了停止，直接跳中断节点，
    # 不要再发一次 LLM 请求。任务路径（finalize → responder）同样受益。
    interrupted = await _check_interrupt_graph(conversation_id)
    if interrupted:
        return Command(update={"interrupted": True}, goto="interrupt_graph_node")

    chat_llm = ChatLlmManager.get_chat_llm()
    response = None
    chunk_count = 0

    async for chunk in chat_llm.astream(state.messages):
        # 先拼再查：这一帧的 text 已经推给前端了，落库必须包含它，前后端才一致。
        response = chunk if response is None else response + chunk

        # 每 10 帧查一次中断标记，别逐字查 Redis（本机虽快但没必要每帧都跑一趟）。
        # 流式吐字中检测到停止：让模型别再吐，把已生成的部分交给 save_ai 落库。
        # 图本身不掐断（照常走到 save_ai → compress → END），只是这一条回复提前收尾。
        # 清掉标记，避免下一轮对话被同一个信号误判成中断。
        chunk_count += 1
        if chunk_count % 10 == 0 and conversation_id is not None and await _check_interrupt_graph(conversation_id):
            client = await get_redis_client()
            if client:
                try:
                    await client.delete(settings.REDIS_STOP_KEY_PREFIX + str(conversation_id))
                except Exception:
                    logger.error("responder 中断标记删除失败，会话id=%s", conversation_id)
            logger.info("responder 流式中断，落库已生成部分：conversation_id=%s", conversation_id)
            break

    if not response:
        response = AIMessage(content="")

    return {
        "messages": response,
    }


async def interrupt_graph_node(state: State, config: RunnableConfig) -> Dict:
    """对话中断逻辑处理边"""
    configurable = config.get("configurable", {})
    conversation_id = configurable.get("conversation_id") or configurable.get("thread_id")

    # 未跑完的（pending / running）就地改成「已中断」并落库；done 保留原状态与 result。
    # 先改好再交给 to_str，状态口径只在这里定一处，to_str 只负责按原样显示。
    tasks = state.task_list
    async with session_scope() as db:
        for task in tasks:
            if task.status not in ("pending", "running"):
                continue
            task.status = "已中断"
            if task.id is None:
                logger.error("任务没有数据库id，跳过状态落库：goal=%s", task.goal)
                continue
            query = Select(AgentTaskEntity).where(AgentTaskEntity.id == task.id)
            db_task = (await db.execute(query)).scalar_one_or_none()
            if not db_task:
                logger.error("数据库中没有id为%s的任务，跳过状态落库", task.id)
                continue
            db_task.status = "已中断"
        await db.commit()

    task_result = AIMessage(
        content=task_list_to_interrupted_str(tasks)
    )
    client = await get_redis_client()

    # task_list 保留改好的"已中断"状态（已落库，checkpoint 里也保持一致）；
    # task_bind_id 不能清——紧跟其后的 save_ai 要靠它把回复绑到本轮任务。
    tail = {
        "task_list": tasks,
        "relevant_user_memories": "",
        "tool_approval": {},
        "task_messages": [],
        "has_tasks": True,
        "running_task_id": None,
    }

    if not client:
        logger.error("redis服务连接异常")
        return {
            "messages": [
                task_result,
                AIMessage(content=INTERRUPT_REPLY),
            ],
            **tail,
        }

    try:
        await client.delete(settings.REDIS_STOP_KEY_PREFIX + str(conversation_id))
    except Exception:
        logger.error("中断标记缓存删除失败，会话id=%s", conversation_id)

    return {
        "messages": [
            task_result,
            AIMessage(content=INTERRUPT_REPLY),
        ],
        **tail,
    }


# ================================ N16 · 对话压缩节点 ================================

# 主 messages 保留的 token 上限。按所用模型的上下文窗口留 25~30% 余量来取，
# 别直接顶到窗口上限；压完会明显低于阈值，所以天然只压一次、不会每轮重复压。
CONVERSATION_MAX_TOKENS = 4000


async def _record_context_tokens(config: RunnableConfig, tokens: int) -> None:
    """把本轮估算的上下文 token 数写回 conversation，供前端展示压缩进度。

    展示用字段，写失败不能影响对话主流程。直接走 Core UPDATE，不触发 ORM
    update_time 的 onupdate，免得「只回写一个数字」也把会话排序顶到最前。
    """
    configurable = (config or {}).get("configurable") or {}
    cid = configurable.get("conversation_id") or configurable.get("thread_id")
    if cid is None:
        return
    try:
        async with session_scope() as db:
            await db.execute(
                text("UPDATE conversation SET context_tokens = :tokens WHERE id = :cid"),
                {"tokens": int(tokens), "cid": int(cid)},
            )
            await db.commit()
    except (ValueError, TypeError):
        logger.warning("上下文 token 数回写跳过：conversation_id=%r", cid)
    except Exception:
        logger.warning("上下文 token 数回写失败：conversation_id=%s", cid, exc_info=True)


async def compress_conversation(state: State, config: RunnableConfig) -> Dict:
    """按 token 阈值压缩主 messages：只删 PG checkpoint 里的旧消息副本。

    位置：全路径末端（save_ai_session_memory 之后、END 之前），纯聊天 / 违规 /
    任务三条分支都汇聚到这里。此时本轮回复已经落完 MySQL + Milvus，删除只影响
    下一轮带进模型的上下文，不会干扰落库节点倒序取 AIMessage 的逻辑。

    设计取舍：
    1. 只做「裁剪」，不做「摘要」。摘要要么额外调一次模型（拖慢已经结束的这轮、
       多一个失败点），要么要加 State 新字段 + 系统提示词第三占位符 + N6 渲染；
       而本会话较早片段可从 Milvus 按需捞回（任务链的 recall_memory 工具），数据并不丢，
       缺的只是一段连贯梗概，不值得为此扩大改动面。
    2. 除回写 conversation.context_tokens 这个展示字段外零副作用：不调模型、不
       interrupt，也绝不返回 task_list / has_tasks 等任务态字段（压缩节点不负责
       重置任务状态）。展示字段写失败只记日志，不能影响这一轮对话。
    3. 项目恒一条 SystemMessage：include_system=True 保留它，且按 id 差集删除，
       双保险保住 messages[0]；start_on="human" 保证裁剪后从用户消息开始。
    4. 只删 checkpoint 的 messages 副本，MySQL chat_message（展示层）与 Milvus
       会话切片都不动；展示层历史与会话召回因此完全不受影响。

    Note:
        1. 主 messages 里不该出现工具流水（都在 task_messages）。万一出现，本节点
           直接跳过压缩：拆散 AIMessage(tool_calls) 与 ToolMessage 会让上游模型
           拒绝继续对话。
        2. RemoveMessage 的 id 必须来自当前 messages 里真实存在的消息；删不存在的
           id 会抛 ValueError。LangGraph 的 add_messages 会给无 id 的消息补 uuid，
           这里仍显式跳过无 id 的消息，宁可少删也不冒异常。
        3. 单条消息本身就超过阈值时，allow_partial=False 不会截断内容，而是把
           这条消息整体排除在裁剪结果之外 —— 实测过：一条超长用户消息会被直接
           删掉。所以下面额外守住「本轮最近一条消息必须留下」和「保留结果里
           必须有用户消息」，任一不满足就整轮跳过：宁可不压，也不删用户原话。
        4. 依赖 State.messages 上的 add_messages reducer 才能生效（当前 State 已有）。

    :param state: 当前图状态，messages 是主对话历史
    :return: 未超阈值 / 含工具流水 / 无法安全裁剪时返回 {}；
             否则返回 {"messages": [RemoveMessage, ...]}，只删被裁掉的旧消息
    """
    messages = state.messages
    result: Dict = {}
    total_tokens = count_tokens_approximately(messages) if messages else 0

    if not messages:
        await _record_context_tokens(config, total_tokens)
        return {}

    # 防御：主 messages 一旦混入工具流水就不压，避免把成对的消息拆开
    if any(isinstance(m, ToolMessage) or getattr(m, "tool_calls", None) for m in messages):
        logger.warning("主 messages 含工具流水，跳过本轮压缩，避免拆散 tool_calls / ToolMessage")
        await _record_context_tokens(config, total_tokens)
        return {}

    if total_tokens > CONVERSATION_MAX_TOKENS:
        try:
            kept = trim_messages(
                messages,
                max_tokens=CONVERSATION_MAX_TOKENS,
                strategy="last",
                token_counter=count_tokens_approximately,
                include_system=True,
                start_on="human",
                allow_partial=False,
            )
        except (ValueError, TypeError) as exc:
            logger.warning("对话压缩无法安全裁剪，本轮跳过：%s", exc)
            await _record_context_tokens(config, total_tokens)
            return result

        # 裁剪结果必须留下本轮最近一条消息，且至少还要有用户消息。
        # 否则说明阈值太小 / 单条消息超长，压下去会丢掉用户刚说的话，整轮放弃。
        last_id = getattr(messages[-1], "id", None)
        if last_id and not any(getattr(m, "id", None) == last_id for m in kept):
            logger.warning("裁剪会删掉本轮最近一条消息，跳过本轮压缩")
        elif not any(isinstance(m, HumanMessage) for m in kept):
            logger.warning("裁剪结果不含用户消息，跳过本轮压缩")
        else:
            kept_ids = {m.id for m in kept if getattr(m, "id", None)}
            to_remove = [
                RemoveMessage(id=m.id)
                for m in messages
                if getattr(m, "id", None) and m.id not in kept_ids
            ]
            if to_remove:
                logger.info(
                    "对话压缩：%s 条约 %s token → 保留 %s 条，删除 %s 条",
                    len(messages), total_tokens, len(kept), len(to_remove),
                )
                result = {"messages": to_remove}
                # 展示值取压缩后的量：用户看到的「占用」应与下一轮真正带进模型的上下文一致
                total_tokens = count_tokens_approximately(kept)

    # 没压、压失败、压成功都记录一次；这个是展示数字，不精确无所谓，但不能缺
    await _record_context_tokens(config, total_tokens)
    return result

