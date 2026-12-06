#创建节点间的通讯类
from typing import Annotated, List, Optional, Dict

from langchain_core.messages import BaseMessage
from langgraph.graph import add_messages
from pydantic import BaseModel, Field


class TaskItem(BaseModel):
    """State 内的任务数据对象：agent_task 表一行的纯数据副本。

    与 AgentTaskEntity（SQLAlchemy ORM 实体）字段对应，但不绑定数据库会话，
    能安全放进 State 并被 checkpoint 序列化。ORM 实体只在节点落库时构造，
    绝不写进 State；落库成功后用 refresh 回填的值创建本对象放入 task_list。
    """

    # 落库自增主键，refresh 后回填；未落库为 None
    id: Optional[int] = None
    # 会话ID，保留作会话归属
    conversation_id: Optional[int] = None
    # 任务绑定ID：与本任务的AI消息共用的UUID（agent_task.task_bind_id 的行内副本）
    task_bind_id: Optional[str] = None
    # 本任务目标
    goal: str
    # 任务状态四档：pending-待执行 running-执行中 done-本条已结束（成败见 result）
    # 已中断-用户点了停止、这条没跑完就被叫停（由 interrupt_graph_node 落库）
    status: str = "pending"
    # 本任务的执行结果，成功或失败都写文本；未执行完为 None
    result: Optional[str] = None


class State(BaseModel):
    # add_messages 是 reducer；default_factory 让 invoke({"messages":[...]}) 不必传齐所有字段
    messages: Annotated[List[BaseMessage], add_messages] = Field(default_factory=list)
    # 0:违规对话 1:纯对话 2:需要执行任务；gate 节点必定覆盖，默认按违规 fail-closed
    type: int = 0
    # 相关得端用户级记忆
    relevant_user_memories: str = ""
    # 任务列表
    task_list: List[TaskItem] = Field(default_factory=list)
    # 临时任务记忆
    task_messages: List[BaseMessage] = Field(default_factory=list)
    # 工具调用确认结果
    tool_approval: Dict = Field(default_factory=dict)
    # 是否有未执行的任务
    has_tasks: bool = True
    # 当前正在运行的 task（agent_task.id，自增整数）；无任务时为 None
    running_task_id: Optional[int] = None
    # 本轮运行模式：work 走完整流程 / chat 强制纯对话（gate 判出任务也不进任务链）。
    # 由前端请求体的 chat_mode 随首轮输入写入，route_after_context 读它做或判断；
    # 未知值一律按 work 处理（fail-open 到常规流程，不会因脏数据把任务静默吞掉）
    chat_mode: str = "work"
    # 本轮对话的任务绑定UUID：save_human 之后由 generate_task_bind_id 生成，
    # save_ai 写进 AI 消息、planner 写进任务行，三者共用一个值把任务绑到具体对话
    task_bind_id: Optional[str] = None
    # 本轮用户已启用的插件（网关注入的原始逗号串），由 load_plugin_context 在 gate 之前写入。
    # 存进 State 的理由：gate 与 planner 自己拼 system message，拿不到 configurable，
    # 而「这位用户到底有没有某项能力」会直接改变它们的判断（比如没有健康插件就不该判成任务）。
    enabled_plugins: str = ""
    # 插件能力说明书的渲染文本（账户库 plugin_prompt + PLUGIN_TOOLS 交叉校验）。
    # 由 load_plugin_context 一次渲染后放进 State，context_build / planner 直接取用；
    # 一轮内只拉一次，且 plugin_board 内部还有 60 秒缓存，正常轮次不产生额外请求。
    plugin_board: str = ""
    # 本会话知识库的渲染文本（「已绑定知识库，里面有《xx.pdf》…」）。
    # 由 load_plugin_context 在 gate 之前一次装配；空串表示这个会话还没传过可用的资料，
    # 此时 gate / planner / 执行层的知识库判据整段不出现（而不是写「不要用」——小模型不遵守否定约束）。
    # 与 enabled_plugins 的区别：知识库是项目自带能力，不是可启停的插件，所以单独一个字段。
    kb_context: str = ""
    # 本轮是否已被用户中断：三个检查点（gate/planner/llm_node）检测到 Redis 停止信号时置 True，
    # 各条件边据此返回 END 截断正常链，避免 Command 的 goto 与原边并行跑出两条回复。
    # 只在单轮内有效，不跨会话留存（checkpoint 里随本轮结束收口）。
    interrupted: bool = False
