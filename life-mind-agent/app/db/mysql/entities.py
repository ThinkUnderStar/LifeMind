from sqlalchemy import (Column, BigInteger, Integer, SmallInteger, String, Text,
                        DateTime, func, Index)

from app.db.mysql.session import Base


class ConversationEntity(Base):
    """AI 会话表"""
    __tablename__ = "conversation"

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment="会话ID")
    user_id = Column(BigInteger, nullable=False, index=True, comment="用户ID")
    title = Column(String(255), nullable=False, default="", comment="会话标题")
    status = Column(SmallInteger, nullable=False, default=0, index=True, comment="0-正常 1-已归档")
    create_time = Column(DateTime, nullable=True, server_default=func.now(), comment="创建时间")
    update_time = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now(), comment="更新时间")
    # 上一轮估算的主对话上下文 token 数（展示用）。由 compress_conversation 每轮回写，
    # 不是模型真实窗口占用；前端按压缩点 4000 × 2 = 8000 作分母显示进度。
    context_tokens = Column(Integer, nullable=False, default=0,
                            comment="上一轮主对话上下文估算 token 数；展示用，越接近 8000 越该压缩")
    deleted = Column(SmallInteger, nullable=False, default=0, comment="0-未删 1-已删")


class ChatMessageEntity(Base):
    """AI 对话消息表"""
    __tablename__ = "chat_message"

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment="消息ID")
    conversation_id = Column(BigInteger, nullable=False, index=True, comment="会话ID")
    role = Column(String(20), nullable=False, comment="消息角色: user-用户 assistant-AI system-系统")
    from_checkpoint_id = Column(String(255), nullable=True,
                               comment="分支源快照ID：本条user消息所在轮的父checkpoint，回溯重生成时从它分叉；仅user消息有值，首轮为NULL")
    task_bind_id = Column(String(36), nullable=True, comment="任务绑定ID：一轮对话的UUID，仅AI(assistant)消息有值，user/system消息为NULL")
    content = Column(Text, nullable=False, comment="消息内容")
    status = Column(SmallInteger, nullable=False, default=0, index=True, comment="0-正常 1-失败")
    create_time = Column(DateTime, nullable=True, server_default=func.now(), comment="创建时间")
    update_time = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now(), comment="更新时间")
    deleted = Column(SmallInteger, nullable=False, default=0, comment="0-未删 1-已删")


class AgentTaskEntity(Base):
    """AI 任务表：一行 = 一个任务（任务即步骤），归属只认 conversation_id；无版本、无计划分组、无变更记录"""
    __tablename__ = "agent_task"
    __table_args__ = (
        Index("idx_conversation", "conversation_id", "id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment="任务ID，主键；展示顺序按 id 升序")
    conversation_id = Column(BigInteger, nullable=False, comment="会话ID，关联 conversation.id；判断同一对话的任务只靠这一列")
    task_bind_id = Column(String(36), nullable=True, comment="任务绑定ID：与生成本任务的AI消息(chat_message.task_bind_id)共用一个UUID；conversation_id仍保留作会话归属")
    goal = Column(String(1000), nullable=False, comment="任务目标，由 planner 从用户原话转写")
    status = Column(String(20), nullable=False, default="pending",
                    comment="任务状态：pending-开始/待执行 running-执行中 done-本条执行已结束（成败见 result，不再区分 failed / retrying） 已中断-用户点停止、这条没跑完就被叫停")
    result = Column(Text, nullable=True, comment="本任务的执行结果（工具产出 / AI 结论，成功或失败都写文本）；未执行完为 NULL。改任务或重跑时清空")
    create_time = Column(DateTime, nullable=True, server_default=func.now(), comment="创建时间")
    update_time = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now(), comment="更新时间")
    deleted = Column(SmallInteger, nullable=False, default=0, comment="0-未删 1-已删")


class KnowledgeBaseEntity(Base):
    """会话知识库：一个会话最多一个库，首个文件上传时懒创建。

    不挂在 conversation 表的字段上（不建 kb_id 列）：库是「资料」，会话是「对话」，
    两者的生命周期本来就不该绑死——清空对话记忆不该删掉上传的文件。
    归属只认 conversation_id，且必须同时校验 user_id，避免拿别人的会话 id 传文件。
    """
    __tablename__ = "knowledge_base"
    __table_args__ = (
        Index("idx_kb_conversation", "conversation_id", "deleted"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment="知识库ID；Milvus 集合名 life_mind_kb_{id}")
    user_id = Column(BigInteger, nullable=False, index=True, comment="归属用户ID")
    conversation_id = Column(BigInteger, nullable=False, comment="归属会话ID；一个会话一个库")
    title = Column(String(255), nullable=False, default="", comment="知识库名称，默认取会话标题")
    document_count = Column(Integer, nullable=False, default=0, comment="已成功入库的文件数（冗余，展示用）")
    enabled = Column(SmallInteger, nullable=False, default=1, comment="1-关联到本会话，参与对话检索；0-不关联，文件保留但不生效")
    create_time = Column(DateTime, nullable=True, server_default=func.now(), comment="创建时间")
    update_time = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now(), comment="更新时间")
    deleted = Column(SmallInteger, nullable=False, default=0, comment="0-正常 1-已删除")


class KbDocumentEntity(Base):
    """知识库文件：一行 = 用户上传的一个文件。

    status 只有「处理中 / 可用 / 失败」三档：上传是同步等的，处理中只是一瞬间的中间态，
    但失败必须留痕——解析失败（扫描件没 OCR、加密 PDF、空文档）要让用户知道为什么没用，
    而不是文件行凭空消失。
    """
    __tablename__ = "kb_document"
    __table_args__ = (
        Index("idx_kbdoc_kb", "kb_id", "deleted"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment="文件ID；也是 Milvus 里的 document_id")
    kb_id = Column(BigInteger, nullable=False, comment="所属知识库ID")
    user_id = Column(BigInteger, nullable=False, index=True, comment="归属用户ID，删除时直接校验")
    file_name = Column(String(255), nullable=False, comment="原始文件名，检索结果里展示的就是它")
    file_path = Column(String(500), nullable=False, comment="落盘相对路径（相对 KB_DOCUMENT_ROOT）")
    file_size = Column(BigInteger, nullable=False, default=0, comment="文件字节数")
    file_ext = Column(String(16), nullable=False, default="", comment="扩展名，pdf/docx/txt/md")
    chunk_count = Column(Integer, nullable=False, default=0, comment="成功写入 Milvus 的块数")
    status = Column(SmallInteger, nullable=False, default=1, comment="0-处理中 1-可用 2-失败")
    error_msg = Column(String(500), nullable=True, comment="失败原因，直接展示给用户")
    create_time = Column(DateTime, nullable=True, server_default=func.now(), comment="创建时间")
    update_time = Column(DateTime, nullable=True, server_default=func.now(), onupdate=func.now(), comment="更新时间")
    deleted = Column(SmallInteger, nullable=False, default=0, comment="0-未删 1-已删")
