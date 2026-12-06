"""聊天与会话记忆相关的流式实现。

三个流式接口（发送 / 中断恢复 / 时间回溯）共用同一段 astream_events 消费逻辑，
区别只在「喂给图什么输入」和「config 里的快照参数」：

- send      : input={"messages": [...]}，config 带本轮开始前的 checkpoint（写进 user 消息行）
- resume    : input=Command(resume=...)，图从 interrupt 处继续，不新增用户消息
- backtrack : input={"messages": [新 HumanMessage]}，config 带 checkpoint_id 从历史快照分叉

向外推三类东西：
1. `responder` 节点产生的文本——这是给用户看的话；
2. 服务插件工具的开始/结束，以及「该打开哪个面板、定位到哪条数据」；
3. 人工确认中断与结束标记。

第 2 类必须按工具归属过滤：内置工具（记忆、联网搜索）只在 agent 内部发生，
推给前端只会多出一种「无插件」的空状态要处理。唯一例外是联网搜索——它耗时太长，
不推进度用户会以为卡住，所以只给它推一条进度帧（不带面板）。
任务分支里 `llm_node` 也在流式产出，
但那是任务执行的中间流水（只该落到 agent_task.result），不是给用户看的话，
所以文本必须按节点名过滤，不能见 chunk 就发。
"""
import asyncio
import json
import logging
from typing import Any, AsyncGenerator, Dict, Optional, Set, Tuple

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from sqlalchemy import func, select, update

from app.agent.nodes import delete_session_memory_since, drop_session_memory_collection, _round_anchor
from app.agent.service_catalog import (
    BUILTIN_PROGRESS_LABELS,
    plugin_of_tool,
    tool_label,
    ui_panel_of,
)
from app.client.base import Identity
from app.db.mysql.entities import AgentTaskEntity, ChatMessageEntity, ConversationEntity
from app.db.mysql.session import session_scope
from app.db.postgresql.session import get_saver
from app.exception.exceptions import BusinessException
from app.schemas.graph.state import State
from app.schemas.web.request import AttachDto, BacktrackDto, ChatDto, ResumeDto
from app.schemas.web.response import PendingInterruptDto
from app.schemas.web.result import Result
from app.services.v1.session_service import require_owned_conversation
from app.services.v1.interrupt_service import clear_interrupt
from app.services.v1 import stream_hub

logger = logging.getLogger(__name__)

# 后台跑图的任务必须留引用，否则可能被 GC 回收掉（asyncio 只保留弱引用）。
_background_tasks: Set[asyncio.Task] = set()

# 主会话那条 SystemMessage 的固定 id。
# context_build 渲染完会沿用这个 id 写回，add_messages 按 id 合并，
# 因此整条会话始终只有一条 system，不会每轮追加出第二条。
SYSTEM_MESSAGE_ID = "life-mind-system"


def _sse(event_type: str, data: Any = None) -> str:
    """
    把一条事件包成 SSE 帧。

    统一成 {"type": ..., "data": ...} 的 JSON，前端按 type 分派：
    text / tool / ui / interrupt / done / error。文本片段也放在 data 里，
    而不是裸字符串，避免前端要为不同事件写两套解析。

    :param event_type: 事件类型
    :param data: 事件负载，None 时不输出该字段（如 done）
    :return: 符合 text/event-stream 的字符串帧
    """
    payload: Dict[str, Any] = {"type": event_type}
    if data is not None:
        payload["data"] = data
    # ensure_ascii=False 保留中文原样；default=str 兜住 interrupt 里可能出现的非 JSON 对象
    return f"data: {json.dumps(payload, ensure_ascii=False, default=str)}\n\n"


def _build_config(
        identity: Identity,
        conversation_id: int,
        enable_web_search: int = 0,
        from_checkpoint_id: Optional[str] = None,
        fork_checkpoint_id: Optional[str] = None,
        enabled_plugins: str = "",
        agent_permission: str = "normal",
) -> Dict[str, Any]:
    """
    构造 LangGraph 的运行配置。

    两个快照参数含义不同，别混用：
    - from_checkpoint_id：本轮开始前的快照，只用于写进 user 消息行（回溯的分叉依据）；
    - fork_checkpoint_id：让图从该快照分叉继续（LangGraph 的 time travel），只有回溯会传。

    :param identity: 当前用户身份（ID + 角色 + 范围），三个值都进 configurable
    :param conversation_id: 会话ID，同时作为 thread_id
    :param enable_web_search: 本轮联网开关，放运行时 config，模型改不了
    :param agent_permission: 本会话信任程度，full 时敏感工具不弹确认；未知值按 normal
    :param from_checkpoint_id: 要记录到消息行上的父快照
    :param fork_checkpoint_id: 要作为父节点分叉的快照
    :param enabled_plugins: 网关注入的插件标识串，llm_node 据此决定绑定哪些服务工具
    :return: RunnableConfig 字典
    """
    configurable: Dict[str, Any] = {
        "user_id": identity.user_id,
        # 角色与范围随身份一起进运行时上下文，服务工具调下游时原样透传。
        # 不写死在 client 层：那等于 agent 用一个固定权限的账号代所有人操作，
        # 用户是 admin 时调不动管理接口，用户只有 read 时反而可能超权。
        "user_roles": identity.roles,
        "user_scopes": identity.scopes,
        # conversation_id 与会话主键同值；thread_id 单独给一份，
        # 兼容节点里 conversation_id or thread_id 的取法
        "conversation_id": conversation_id,
        "thread_id": str(conversation_id),
        "enable_web_search": enable_web_search,
        # 信任程度按会话走；只有显式 full 才放行，其他一律 normal（fail-closed）
        "agent_permission": "full" if agent_permission == "full" else "normal",
        # 插件集合放在 configurable 而不是 State：它属于"这次请求的运行时上下文"，
        # 放进 State 会随 checkpoint 粘住，用户停用插件后旧快照里还留着旧集合
        "enabled_plugins": enabled_plugins or "",
    }
    if from_checkpoint_id:
        configurable["from_checkpoint_id"] = from_checkpoint_id
    if fork_checkpoint_id:
        configurable["checkpoint_id"] = fork_checkpoint_id
    return {
        "configurable": configurable,
        # 递归上限：LangGraph 默认 25 太紧。任务分支每跑一步要过 llm_node → approval_gate
        # → run_tool 三个 super-step，一条正常的多工具任务（查询 + 修改 + 回查）就要十几步；
        # 模型多试两轮就会在写最终回复那一刻撞满，抛 GraphRecursionError，
        # 用户看到的是文字已流出又弹「对话执行失败」。
        # 真正的止损由 nodes.llm_node 的 _TASK_STEP_LIMIT 负责（收口成一句说明），
        # 这里只保证它还来得及收口，不会先被图的上限拦下。
        "recursion_limit": 50,
    }


async def _load_thread_state(
        graph: CompiledStateGraph,
        config: Dict,
) -> Tuple[bool, Optional[str]]:
    """
    读取线程当前状态，一次查询拿两样东西。

    原本只有「是否有历史」这一个用途（决定要不要补 SystemMessage）；
    回溯需要知道本轮开始前的 checkpoint_id，两件事都来自同一个 aget_state，
    分成两次查没有意义。

    :param graph: 编译后的图
    :param config: 带 thread_id 的运行配置
    :return: (是否已有消息, 当前 checkpoint_id)；查询失败按「无历史、无快照」处理
    """
    try:
        snapshot = await graph.aget_state(config)
    except Exception:
        # 查不到不代表不能聊，交给后续节点自己处理；这里只决定要不要补 system
        logger.warning("读取会话状态失败，按首轮处理", exc_info=True)
        return False, None

    if snapshot is None:
        return False, None

    values = getattr(snapshot, "values", None) or {}
    has_history = bool(values.get("messages"))

    checkpoint_id: Optional[str] = None
    try:
        configurable = (getattr(snapshot, "config", None) or {}).get("configurable") or {}
        checkpoint_id = configurable.get("checkpoint_id")
    except Exception:
        checkpoint_id = None

    return has_history, checkpoint_id


async def _load_pending_payload(
        graph: CompiledStateGraph,
        conversation_id: int,
) -> Optional[Dict[str, Any]]:
    """
    取这条线程上还挂着的确认载荷，没有则返回 None。

    与 `get_pending_interrupt_service` 同源（都看 snapshot.next + tasks[].interrupts），
    但这里只要裸载荷，不需要 Result 外壳——调用方是流式生成器，出错时按「没有挂起」降级。

    :param graph: 编译后的图
    :param conversation_id: 会话ID，即 thread_id
    :return: interrupt 的 value；无挂起或查询失败返回 None
    """
    try:
        snapshot = await graph.aget_state({"configurable": {"thread_id": str(conversation_id)}})
    except Exception:
        logger.warning("发送前查询挂起中断失败：conversation_id=%s", conversation_id, exc_info=True)
        return None

    if snapshot is None or not getattr(snapshot, "next", None):
        return None

    for task in getattr(snapshot, "tasks", ()) or ():
        interrupts = getattr(task, "interrupts", None) or ()
        if interrupts:
            return getattr(interrupts[0], "value", None)
    return None


async def _stream_graph(
        graph: CompiledStateGraph[State],
        graph_input: Any,
        config: Dict[str, Any],
        scene: str,
) -> AsyncGenerator[str, None]:
    """
    消费图的流式事件并转成 SSE 帧。

    三个入口（send / resume / backtrack）只有 graph_input 不同，事件处理完全一致，
    集中在这里，避免三处各写一份、某一处忘了过滤 llm_node 就把任务流水泄给用户。

    事件类型：
    - text      普通的回复片段，前端追加显示
    - tasks     任务清单整表快照，前端挂在当前这条回复上方看每条执行状况
    - tool      服务插件工具开始/结束，前端可显示「正在创建事项」
    - ui        该打开哪个服务面板以及定位到什么数据，前端据此渲染子页面
    - interrupt approval_gate 触发人工确认，前端弹窗后用恢复接口继续
    - done      本轮结束
    - error     执行失败，前端提示

    tool 与 ui 的取舍：内置工具（联网搜索、记忆检索）不推这两个事件。
    它们是 agent 自己的能力，不属于任何插件，推了只会让前端多一种要处理的空插件状态。
    `plugin_of_tool` 返回 None 即跳过。

    例外是 `BUILTIN_PROGRESS_LABELS` 里登记的内置工具（目前只有 web_search）：
    它一次要跑十几到几十秒，全程静默用户会以为卡死，所以只推 tool 进度帧、不推 ui 面板帧。

    :param graph: 已编译的图
    :param graph_input: 图输入，普通字典或 Command(resume=...)
    :param config: 运行配置
    :param scene: 场景名，只用于错误日志定位
    :yield: SSE 帧字符串
    """
    try:
        # 任务清单只在下面这三个节点结束时变（planner 建表、assemble 置 running、
        # check_step 置 done）；finalize 返回空表，见下面的跳过逻辑。
        task_nodes = ("planner", "assemble", "check_step")
        last_tasks = None

        async for event in graph.astream_events(
                input=graph_input,
                config=config,
                version="v2",
        ):
            event_name = event.get("event")
            metadata = event.get("metadata") or {}

            # 只推 responder 的 token：gate / planner / llm_node 的流一律丢弃
            if event_name == "on_chat_model_stream" and metadata.get("langgraph_node") == "responder":
                chunk = event.get("data", {}).get("chunk")
                content = getattr(chunk, "content", "")
                if content:
                    yield _sse("text", content)

            # 任务清单：整表覆盖推送，前端挂在当前这条回复上方，看到每条走到哪了。
            # finalize 会返回空 task_list（收尾只清 State，结论已由 check_step 落库），
            # 这里跳过空表，否则刚跑完就会把列表擦掉、用户来不及看结果。
            if event_name == "on_chain_end" and metadata.get("langgraph_node") in task_nodes:
                output = (event.get("data") or {}).get("output")
                tasks = output.get("task_list") if isinstance(output, dict) else None
                if tasks:
                    rows = [
                        task.model_dump() if hasattr(task, "model_dump") else dict(task)
                        for task in tasks
                    ]
                    # 只推本轮的任务：上一轮停在人工确认上时 State 里的 task_list 没被清空，
                    # planner 会把新任务接在旧任务后面。取最后一条的 bind 当本轮标识——
                    # 新任务总是追加在末尾，同 bind 的才是这一轮排的。
                    bind = rows[-1].get("task_bind_id")
                    if bind:
                        rows = [r for r in rows if r.get("task_bind_id") == bind]
                    frames = [
                        {
                            "id": r.get("id"),
                            "goal": r.get("goal"),
                            "status": r.get("status"),
                            "result": r.get("result"),
                        }
                        for r in rows
                    ]
                    # 同一步可能被两个节点连着返回同一份清单，重复帧会让前端白刷一次
                    if frames != last_tasks:
                        last_tasks = frames
                        yield _sse("tasks", frames)

            # 服务插件工具：开始与结束成对推送，两端带同一个 id，前端据此配对
            # （开始显示进度、结束收起）。只给工具名派生的动作名，不给入参——
            # 入参里有用户的原始话术，前端用不上，没必要复制一份进事件流。
            if event_name in ("on_tool_start", "on_tool_end"):
                tool_name = event.get("name") or ""
                plugin_key = plugin_of_tool(tool_name)

                # 内置工具（记忆、联网搜索、任务清单）不属于任何插件，不推
                if plugin_key:
                    run_id = str(event.get("run_id") or "")
                    started = event_name == "on_tool_start"
                    yield _sse("tool", {
                        "id": run_id,
                        "phase": "start" if started else "end",
                        "plugin": plugin_key,
                        "action": tool_label(tool_name),
                    })

                    # 面板只在开始推一次：这时参数齐全，能定位到具体日期或具体那条数据。
                    # 结束时不重推，否则前端同一块面板会被刷新两遍，用户看到闪一下
                    if started:
                        panel = ui_panel_of(tool_name, (event.get("data") or {}).get("input"))
                        if panel:
                            yield _sse("ui", {"id": run_id, **panel})
                elif tool_name in BUILTIN_PROGRESS_LABELS:
                    # 例外：耗时长到用户会以为卡住的内置工具，只推进度、不推面板
                    # （plugin 写死 builtin，前端只读 action 文案，不会因此多出插件页）
                    yield _sse("tool", {
                        "id": str(event.get("run_id") or ""),
                        "phase": "start" if event_name == "on_tool_start" else "end",
                        "plugin": "builtin",
                        "action": BUILTIN_PROGRESS_LABELS[tool_name],
                    })

            # 人工确认中断：把确认信息原样交给前端，由前端决定 approve / reject
            if event_name == "on_chain_stream":
                chunk = event.get("data", {}).get("chunk")
                if isinstance(chunk, dict) and "__interrupt__" in chunk:
                    interrupts = chunk.get("__interrupt__") or []
                    first = interrupts[0] if interrupts else None
                    value = getattr(first, "value", None) if first is not None else None
                    # 带上 Interrupt.id：前端回传后 resume 按 id 精确指定这张卡，
                    # 不走 thread 的 current 指针（回溯分叉后会指向旧链的卡）
                    yield _sse("interrupt", _with_interrupt_id(value, first))

        yield _sse("done")

    except Exception:
        logger.exception(
            "%s 流式执行失败：configurable=%s",
            scene, config.get("configurable"),
        )
        yield _sse("error", "对话执行失败，请稍后重试")


def _spawn_stream(
        session: stream_hub.StreamSession,
        graph: CompiledStateGraph[State],
        graph_input: Any,
        config: Dict[str, Any],
        scene: str,
) -> None:
    """
    在独立后台任务里跑图，把帧写进会话缓冲；SSE 连接不参与图的生命周期。

    这是刷新续传的关键：浏览器断开只会让 `_stream_from_hub` 停止读，
    后台任务照常把整轮跑完并落库。任务引用放进模块级 set 防止被 GC。
    """
    async def drive() -> None:
        try:
            async for frame in _stream_graph(graph, graph_input, config, scene):
                session.publish(frame)
        except asyncio.CancelledError:
            # 正常路径不会走到（没人 cancel 它）；真被取消也要收尾，否则重连会一直等
            session.finish()
            raise
        except Exception:
            logger.exception("%s 后台执行失败", scene)
            session.publish(_sse("error", "对话执行失败，请稍后重试"))
        finally:
            session.finish()

    task = asyncio.create_task(drive())
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


async def _stream_from_hub(
        session: stream_hub.StreamSession,
        after_seq: int = -1,
) -> AsyncGenerator[str, None]:
    """
    从帧缓冲读 SSE：先补发前端没收到的帧，再跟着后台任务实时续推。

    :param session: 该会话本轮的帧缓冲（由入口 create，或 attach 时按会话 id 找回）
    :param after_seq: 前端已收到的最后一帧下标，-1 表示从头读
    """
    cursor = max(after_seq + 1, 0)

    while True:
        # 顺序不能反：先清事件再检查缓冲。反过来会漏掉「检查完、清事件前」写入的那一帧，
        # 前端就永远等在那儿。清完之后有新帧会重新 set 事件，wait 立即返回。
        session.changed.clear()

        while cursor < len(session.frames):
            frame = session.frames[cursor]
            cursor += 1
            yield frame

        if session.done:
            return
        await session.changed.wait()


async def attach_stream_service(attach_dto: AttachDto) -> AsyncGenerator[str, None]:
    """
    断线重连：从帧缓冲补发断线期间攒下的帧，然后跟着后台任务继续推。

    缓存找不到（agent 重启、轮次已结束太久被清掉）时发一帧 `expired` 让前端降级，
    不抛异常——重连失败不该把界面卡死，前端还有快照兜底。
    """
    session = stream_hub.get(attach_dto.conversation_id)
    if session is None:
        logger.info("重连未找到帧缓冲：conversation_id=%s", attach_dto.conversation_id)
        yield _sse("expired")
        return

    async for frame in _stream_from_hub(session, attach_dto.after_seq):
        yield frame


def _with_interrupt_id(value: Any, interrupt_obj: Any) -> Any:
    """把 LangGraph Interrupt.id 附加到发给前端的确认载荷上。

    前端回传这个 id 后，resume 用 `Command(resume={id: payload})` 精确指定要恢复的中断，
    而不是按 thread 的 current 指针捞「当前那张卡」——后者会在回溯分叉后捞到旧链上
    没签完字的卡（2026-12-03 误删日程的根因）。

    payload 仍是原来的 dict（question/options/anchor），只是多一个字段；approval_gate
    消费的是 resume 回来的 choice/edit，不受影响。非 dict 载荷原样返回，避免破坏前端。
    """
    interrupt_id = getattr(interrupt_obj, "id", None)
    if not interrupt_id or not isinstance(value, dict):
        return value
    return {**value, "interrupt_id": interrupt_id}


async def assert_has_pending_interrupt(graph: CompiledStateGraph, conversation_id: int) -> None:
    """
    确认这条线程确实停在某个 interrupt 上，供 resume 前校验。

    为什么要单独查一次：`Command(resume=...)` 在「没有挂起节点」的线程上不会有意义，
    图会拿一个空输入继续跑（或直接报错），用户看到的是"点了同意但什么都没发生"。
    更常见的是前端重复提交同一个确认，第二次其实已经被处理过了。

    校验必须在路由里 await，不能放在流式生成器内部：生成器被 StreamingResponse 迭代时
    响应头已经发出去了，那时抛异常只能变成流里的 error 帧，前端拿不到 400。

    :param graph: 编译后的图
    :param conversation_id: 会话ID，即 thread_id
    :raises BusinessException: 线程不存在或没有挂起的节点
    """
    try:
        snapshot = await graph.aget_state({"configurable": {"thread_id": str(conversation_id)}})
    except Exception:
        logger.warning("恢复前查询线程状态失败：conversation_id=%s", conversation_id, exc_info=True)
        raise BusinessException(message="会话状态暂不可用，请稍后重试", code=500)

    # next 是「下一步要执行的节点」；interrupt 挂起时指向被中断的那个节点
    pending = getattr(snapshot, "next", None) if snapshot is not None else None
    if not pending:
        raise BusinessException(message="当前没有待确认的操作，可能已经处理过了", code=400)


async def assert_confirm_fresh(
        graph: CompiledStateGraph,
        conversation_id: int,
        anchor: Optional[str],
        interrupt_id: Optional[str] = None,
) -> None:
    """
    确认卡是否「当前挂起的那一张、且属于当前这一轮」，供 resume 前拦截过期确认。

    和 `assert_has_pending_interrupt` 的分工：那个只管「有没有挂起」，管不了「挂起的是哪一张、
    哪一轮」。一张几天前的卡也能通过它，因为线程确实还挂着——这正是 2026-12-03 那次
    误删日程的来源：卡片是三天前的，点同意照样执行。

    两道校验：
    1. interrupt_id（精确寻址）：前端回传的 id 必须等于当前 pending 中断的 Interrupt.id。
       发卡和 pending 查询都会把 id 附在载荷里，前端存浏览器、刷新后原样带回。
       老请求没带 id → 直接拒绝（不再像 anchor 那样放行）。
    2. anchor（轮次指纹）：`_round_anchor`（用户消息条数 + 末条摘要），与 approval_gate
       发卡时算的是同一个函数，挡掉「id 对但轮次已翻篇」的情况。

    两者共用一次 aget_state。查询失败按「放行」处理（fail-open），与原有口径一致：
    真正的兜底在 approval_gate 里的 `_same_round`，比对不符会强制 reject、工具不执行。

    :param graph: 编译后的图
    :param conversation_id: 会话ID，即 thread_id
    :param anchor: 前端回传的轮次指纹，可空
    :param interrupt_id: 前端回传的确认卡唯一 id，缺失直接拒绝
    :raises BusinessException: 卡片不是当前挂起的那张，或来自已经翻篇的轮次
    """
    if not interrupt_id:
        # 老卡（12-02 那批）没有 id，也没有 anchor；此前空 anchor 直接放行是误删的口子
        raise BusinessException(message="确认卡缺少唯一标识，请刷新会话重新发起确认", code=400)

    try:
        snapshot = await graph.aget_state({"configurable": {"thread_id": str(conversation_id)}})
    except Exception:
        logger.warning("确认归属校验时查询线程状态失败：conversation_id=%s", conversation_id, exc_info=True)
        return

    if snapshot is None:
        return

    # 当前线程真正挂起的中断 id 集合：只认 snapshot.tasks[].interrupts[]，
    # 不查 checkpoint_writes 的 __interrupt__（那是全历史追加写，含已 resume 过的老卡）
    current_ids = {
        getattr(intr, "id", None)
        for task in (getattr(snapshot, "tasks", ()) or ())
        for intr in (getattr(task, "interrupts", None) or ())
        if getattr(intr, "id", None)
    }
    if current_ids and interrupt_id not in current_ids:
        logger.warning("确认卡 id 不匹配：conversation_id=%s 卡片id=%s 当前挂起=%s",
                       conversation_id, interrupt_id, list(current_ids))
        raise BusinessException(message="这张确认卡已经失效；请刷新会话重新发起操作", code=400)

    values = getattr(snapshot, "values", None) or {}
    current = _round_anchor(values.get("messages") or [])
    if anchor and current != str(anchor):
        logger.warning("确认卡已过期：conversation_id=%s 卡片轮次=%s 当前轮次=%s",
                       conversation_id, anchor, current)
        raise BusinessException(message="这条确认属于之前的对话，已经失效；请刷新会话重新发起", code=400)


async def get_pending_interrupt_service(
        graph: CompiledStateGraph,
        conversation_id: int,
) -> Result[PendingInterruptDto]:
    """
    查询这条会话当前是否停在人工确认上，并把中断载荷一并返回。

    与 `assert_has_pending_interrupt` 的区别：那个用于 resume 前拦截非法恢复，
    没有就抛 400；这里用于前端重连时「问一句」，没有中断是正常状态，不能报错。

    取载荷的路径是 snapshot.tasks[].interrupts[]，不是 `__interrupt__`——
    后者只在流式事件的 chunk 里出现，静态查询拿不到。

    :param graph: 编译后的图
    :param conversation_id: 会话ID，即 thread_id
    :return: has_pending + 中断载荷；查询失败按「没有挂起」返回，不打断前端
    """
    try:
        snapshot = await graph.aget_state({"configurable": {"thread_id": str(conversation_id)}})
    except Exception:
        logger.warning("查询挂起中断失败：conversation_id=%s", conversation_id, exc_info=True)
        return Result.success(data=PendingInterruptDto(has_pending=False, interrupt=None))

    if snapshot is None or not getattr(snapshot, "next", None):
        return Result.success(data=PendingInterruptDto(has_pending=False, interrupt=None))

    interrupt_value: Any = None
    # 同一线程只会在一个节点上挂起；多个 task 都带 interrupts 时取第一个即可
    for task in getattr(snapshot, "tasks", ()) or ():
        interrupts = getattr(task, "interrupts", None) or ()
        if interrupts:
            # 与 SSE 发卡帧同源：载荷里带上 id，刷新后从接口重取也能拿到
            interrupt_value = _with_interrupt_id(getattr(interrupts[0], "value", None), interrupts[0])
            break

    return Result.success(data=PendingInterruptDto(has_pending=True, interrupt=interrupt_value))


async def chat_with_agent_service(
        graph: CompiledStateGraph[State],
        identity: Identity,
        chat_dto: ChatDto,
        enabled_plugins: str = "",
) -> AsyncGenerator[str, None]:
    """
    聊天接口的流式实现：把一轮用户消息喂给图，边跑边把回复推给前端。

    首轮补一条空的 SystemMessage 占位：context_build 会读 messages[0] 的 id 后整条覆盖，
    没有这条会出现第二条 system。已有历史时不补。

    同时把「本轮开始前的 checkpoint_id」塞进 config，由 save_human 写进这条用户消息行，
    供之后的时间回溯定位分叉点。

    :param graph: 已编译的图（由路由层通过 get_graph 取到，惰性编译）
    :param identity: 当前用户身份（ID + 角色 + 范围），三个值都进运行时 config
    :param chat_dto: 本轮请求体
    :yield: SSE 帧字符串
    """
    # 新一轮开始：先清掉上一轮可能残留的停止信号。
    # 用户在上一轮已经收尾之后才点停止、或者停止信号刚好赶在图跑完那一刻写入时，
    # 那个 "1" 会在 Redis 里躺满 TTL（600s），下一轮一进 gate 就被判成中断——
    # 用户看到的是「莫名其妙自己停了」，还以为是 bug。
    # 位置刻意放在这里而不是图入口节点：save_human 要写 MySQL + Milvus（几百毫秒起步），
    # 真正开跑前写进来的停止信号不该被这次清理吃掉。
    await clear_interrupt(chat_dto.conversation_id)

    # 这条线程还停在上一轮的确认上，就不能喂新消息：LangGraph 会沿着那个挂起节点继续跑，
    # `interrupt()` 带着旧参数原样重放，用户点一次「同意」执行的就是几天前的操作
    #（2026-12-03 删掉 item 126 就是这么来的）。
    # 这里不跑图，只把旧卡片原样还给前端并说明原因，用户处理掉那张卡再发。
    stale_pending = await _load_pending_payload(graph, chat_dto.conversation_id)
    if stale_pending is not None:
        logger.info("发送被拦下：线程仍停在上一轮确认上，conversation_id=%s", chat_dto.conversation_id)
        yield _sse("interrupt", stale_pending)
        yield _sse("text", "这条会话还停在上一轮的确认上。先处理那张卡片（同意或拒绝），再发新消息。")
        yield _sse("done")
        return

    # 先按最小配置查一次状态，拿到 checkpoint 后重建 config（_build_config 只认最终值）
    has_history, checkpoint_id = await _load_thread_state(
        graph,
        _build_config(identity, chat_dto.conversation_id, chat_dto.enable_web_search,
                      enabled_plugins=enabled_plugins,
                      agent_permission=chat_dto.agent_permission),
    )

    config = _build_config(
        identity=identity,
        conversation_id=chat_dto.conversation_id,
        enable_web_search=chat_dto.enable_web_search,
        from_checkpoint_id=checkpoint_id,
        enabled_plugins=enabled_plugins,
        agent_permission=chat_dto.agent_permission,
    )

    messages: list = []
    if not has_history:
        # 首轮补一条 system 占位：context_build 会读 messages[0] 的 id 后整条覆盖渲染。
        # 内容留空即可，这一轮之前没有任何节点会展示它。
        messages.append(SystemMessage(content="", id=SYSTEM_MESSAGE_ID))
    messages.append(HumanMessage(content=chat_dto.content))

    session = stream_hub.create(chat_dto.conversation_id)
    # chat_mode 随首轮输入写进 State：route_after_context 读它决定要不要强制走纯对话。
    # 放 State 而不是 config，是因为条件边只拿得到 state；resume 时不重传，
    # 靠 checkpoint 里的值继续生效（确认卡恢复不该改变本轮模式）。
    _spawn_stream(session, graph, {"messages": messages, "chat_mode": chat_dto.chat_mode}, config, "对话")
    async for frame in _stream_from_hub(session):
        yield frame


async def resume_chat_service(
        graph: CompiledStateGraph[State],
        identity: Identity,
        resume_dto: ResumeDto,
        enabled_plugins: str = "",
) -> AsyncGenerator[str, None]:
    """
    中断恢复：把用户对工具调用的选择回传给图，从 interrupt 处继续跑。

    resume 的值必须与 approval_gate 里 interrupt 的读取方式一致：
    节点读 `user_choice["choice"]`，edit 分支还要读 `user_choice["edit"]`，
    所以两个键都要给，reject 时 edit 给空串即可（不会被读取）。

    不补 SystemMessage：线程里已有历史，补了就是第二条 system。
    也不传 from_checkpoint_id：resume 不产生新的用户消息，写不进去也不该写。

    :param graph: 已编译的图
    :param identity: 当前用户身份（ID + 角色 + 范围）
    :param resume_dto: 会话ID、选择、编辑内容、联网开关
    :yield: SSE 帧字符串
    :raises BusinessException: choice=edit 但没给编辑内容
    """
    if resume_dto.choice == "edit" and not (resume_dto.edit_content or "").strip():
        # 前端弹窗选"编辑"却没提交内容，属于非法请求；放过去节点里会拼出 "edit:" 空内容
        raise BusinessException(message="选择编辑时必须提供修改后的内容", code=400)

    config = _build_config(identity, resume_dto.conversation_id, resume_dto.enable_web_search,
                           enabled_plugins=enabled_plugins,
                           agent_permission=resume_dto.agent_permission)

    # payload 仍是 approval_gate 期望的形状（choice/edit/anchor），
    # 外面套一层 {interrupt_id: ...} 让 LangGraph 只恢复这张卡：
    # 不带 id 时 resume 按 thread 的 current 指针找挂起点，回溯分叉后会打到旧链那张卡。
    resume_payload = {
        "choice": resume_dto.choice,
        "edit": resume_dto.edit_content or "",
        # 原样带回发卡时的轮次指纹，approval_gate 据此判断这张卡是否已经过期
        "anchor": resume_dto.anchor or "",
    }
    # interrupt_id 已在路由层经 assert_confirm_fresh 校验非空且匹配当前挂起卡；
    # 这里再兜一层：万一漏过，退回旧的裸 payload 也不会静默恢复错误的卡（approval_gate 的
    # _same_round 会强制 reject）。LangGraph 的 dict key 必须是 32 位 hex 才会被识别为
    # 按 id 指定，Interrupt.id 正好是这个格式。
    graph_input = Command(
        resume={resume_dto.interrupt_id: resume_payload} if resume_dto.interrupt_id else resume_payload
    )

    session = stream_hub.create(resume_dto.conversation_id)
    _spawn_stream(session, graph, graph_input, config, "中断恢复")
    async for frame in _stream_from_hub(session):
        yield frame


async def clear_conversation_memory_service(user_id: int, conversation_id: int) -> Result[None]:
    """
    删除一个会话的全部记忆（**不可恢复**）。

    四处都要清，漏一处就会出现「前端看不到但模型还记得」：
    1. PostgreSQL checkpoint：`adelete_thread` 删掉这条 thread 的所有快照；
    2. Milvus：drop 该会话专属集合，并清掉进程内的「已建表」缓存；
    3. MySQL chat_message：软删，保留归档但不再参与展示与检索；
    4. MySQL agent_task：软删，避免任务清单从已清空的记忆里"复活"；
    5. conversation.context_tokens：归零，否则前端上下文圆环还显示清空前的用量。

    不删 conversation 行本身：删会话是另一个接口，两者刻意分开。

    跨存储不在同一个事务里，顺序上先删图状态、再删向量、最后删 MySQL：
    前两步失败会中途抛错（前端可重试），MySQL 放在最后能保证「图已经没了但消息还在」
    比反过来更容易恢复——消息还在，用户看得到，也知道发生了什么。

    :param user_id: 网关注入的用户ID
    :param conversation_id: 目标会话ID
    :return: 无数据的成功响应
    :raises BusinessException: 404 会话不存在或无权访问
    """
    await require_owned_conversation(user_id, conversation_id)

    # 1. checkpoint 线程（thread_id 与 conversation_id 同值）
    await get_saver().adelete_thread(str(conversation_id))

    # 2. 该会话的向量集合。drop 后必须清缓存，否则下次写入会以为集合还在、跳过建表
    dropped = await drop_session_memory_collection(user_id, conversation_id)

    # 3. 消息与任务：一条 UPDATE 批量软删，比逐行改省往返
    async with session_scope() as db:
        await db.execute(
            update(ChatMessageEntity)
            .where(
                ChatMessageEntity.conversation_id == conversation_id,
                ChatMessageEntity.deleted == 0,
            )
            .values(deleted=1)
        )
        await db.execute(
            update(AgentTaskEntity)
            .where(
                AgentTaskEntity.conversation_id == conversation_id,
                AgentTaskEntity.deleted == 0,
            )
            .values(deleted=1)
        )
        await db.execute(
            update(ConversationEntity)
            .where(ConversationEntity.id == conversation_id)
            .values(context_tokens=0)
        )
        await db.commit()

    logger.info(
        "会话记忆已清除：user_id=%s conversation_id=%s milvus_dropped=%s",
        user_id, conversation_id, dropped,
    )
    return Result.success(message="会话记忆已清除")


async def backtrack_chat_service(
        graph: CompiledStateGraph[State],
        identity: Identity,
        backtrack_dto: BacktrackDto,
        enabled_plugins: str = "",
) -> AsyncGenerator[str, None]:
    """
    时间回溯：改写一条历史用户消息，并从它之前的状态重新生成。

    与「重新发一条新消息」的区别在于状态起点：这里用该消息的 from_checkpoint_id
    让图从历史快照分叉，而不是接着最新状态往下走，所以旧回复不会变成新回复的上下文。

    旧数据怎么处理（都只影响这条消息之后）：
    - chat_message：把该消息及其之后的全部软删。之所以不「就地改写内容」，
      是因为图入口的 save_human 会再插一条新行——就地改会变成一条旧行 + 一条新行重复。
    - agent_task：按时间清掉该消息之后的轮次产生的任务，否则任务清单会带着旧结论复活。
    - Milvus：按 create_time 删掉之后的切片，避免模型"记得"已被撤销的内容。

    首条消息没有父快照（from_checkpoint_id 为 NULL）时，等价于"从头开始"：
    清空线程后重新补一条 SystemMessage 占位。

    :param graph: 已编译的图
    :param identity: 当前用户身份（ID + 角色 + 范围）
    :param backtrack_dto: 会话ID、被改写的消息ID、新内容
    :yield: SSE 帧字符串
    :raises BusinessException: 404 消息不存在 / 400 消息不是用户消息
    """
    # 下面的清库、删向量、打日志只需要 ID；完整身份只传给 _build_config
    user_id = identity.user_id

    async with session_scope() as db:
        query = select(ChatMessageEntity).where(
            ChatMessageEntity.id == backtrack_dto.message_id,
            ChatMessageEntity.conversation_id == backtrack_dto.conversation_id,
            ChatMessageEntity.deleted == 0,
        )
        message = (await db.execute(query)).scalar_one_or_none()

        if message is None:
            raise BusinessException(message="消息不存在或已被删除", code=404)

        if message.role != "user":
            # 只允许改写用户自己的话。改 AI 消息等于让模型否认自己说过的话，语义不成立
            raise BusinessException(message="只能从用户消息处回溯", code=400)

        from_checkpoint_id = message.from_checkpoint_id
        message_time = message.create_time
        message_id = message.id

        # 这条消息之前还有没有别的用户消息。
        # 用来区分「首条消息」和「老数据缺快照」：两者 from_checkpoint_id 都是 NULL，
        # 但前者可以清空线程从头开始，后者清空会把整段历史一起丢掉。
        earlier_user_messages = (await db.execute(
            select(func.count()).select_from(ChatMessageEntity).where(
                ChatMessageEntity.conversation_id == backtrack_dto.conversation_id,
                ChatMessageEntity.role == "user",
                ChatMessageEntity.id < message_id,
                ChatMessageEntity.deleted == 0,
            )
        )).scalar_one()

    if not from_checkpoint_id and earlier_user_messages > 0:
        # 加列之前产生的历史消息没有快照可回，只能拒绝；静默清空线程会连带删掉前面所有轮次
        raise BusinessException(
            message="这条消息缺少历史快照，无法回溯；请从更早的消息处操作或重新开始会话",
            code=400,
        )

    # 和 send 同理：重新生成也是一轮新的图运行，先清掉上一轮残留的停止信号，
    # 否则用户上一轮点过停止、这一轮刚点重新生成就会被立刻判中断。
    # 放在清库之前：下面的软删 + 向量裁剪要几秒，期间的停止信号必须能活下来。
    await clear_interrupt(backtrack_dto.conversation_id)

    # ---------- 1. 清掉这条消息及之后的 MySQL 数据 ----------
    async with session_scope() as db:
        await db.execute(
            update(ChatMessageEntity)
            .where(
                ChatMessageEntity.conversation_id == backtrack_dto.conversation_id,
                ChatMessageEntity.id >= message_id,
                ChatMessageEntity.deleted == 0,
            )
            .values(deleted=1)
        )
        if message_time is not None:
            # 任务没有 message_id，只能按时间圈定；同一秒内产生的任务会一起被清，
            # 这比"留着旧任务让清单复活"更安全
            await db.execute(
                update(AgentTaskEntity)
                .where(
                    AgentTaskEntity.conversation_id == backtrack_dto.conversation_id,
                    AgentTaskEntity.create_time >= message_time,
                    AgentTaskEntity.deleted == 0,
                )
                .values(deleted=1)
            )
        await db.commit()

    # ---------- 2. 清掉之后的向量切片 ----------
    if message_time is not None:
        await delete_session_memory_since(
            user_id=user_id,
            conversation_id=backtrack_dto.conversation_id,
            create_time_text=message_time.isoformat(sep=" "),
        )

    # ---------- 3. 从历史快照分叉，重新生成 ----------
    messages: list = []
    if from_checkpoint_id:
        config = _build_config(
            identity=identity,
            conversation_id=backtrack_dto.conversation_id,
            enable_web_search=backtrack_dto.enable_web_search,
            from_checkpoint_id=from_checkpoint_id,
            fork_checkpoint_id=from_checkpoint_id,
            enabled_plugins=enabled_plugins,
            agent_permission=backtrack_dto.agent_permission,
        )
    else:
        # 首条消息的回溯：没有可用快照，只能清空线程从头开始
        await get_saver().adelete_thread(str(backtrack_dto.conversation_id))
        config = _build_config(identity=identity, conversation_id=backtrack_dto.conversation_id,
                               enable_web_search=backtrack_dto.enable_web_search,
                               enabled_plugins=enabled_plugins,
                               agent_permission=backtrack_dto.agent_permission)
        messages.append(SystemMessage(content="", id=SYSTEM_MESSAGE_ID))

    messages.append(HumanMessage(content=backtrack_dto.content))

    logger.info(
        "时间回溯：user_id=%s conversation_id=%s from_message=%s fork=%s",
        user_id, backtrack_dto.conversation_id, message_id, bool(from_checkpoint_id),
    )

    session = stream_hub.create(backtrack_dto.conversation_id)
    # 回溯会从旧快照分叉重跑，旧快照里的 chat_mode 可能是切换前的，所以这里显式带上，
    # 避免「刚切成纯对话、改写上一句却仍去动工具」这种模式串味
    _spawn_stream(session, graph, {"messages": messages, "chat_mode": backtrack_dto.chat_mode},
                  config, "时间回溯")
    async for frame in _stream_from_hub(session):
        yield frame
