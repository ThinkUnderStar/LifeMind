"""会话知识库：建库、上传、列表、删除、清空。

设计口径（与 Aura 的对齐点与差异点都写在这里，避免以后翻不出来）：

- **一个会话一个库**，首个文件上传时懒创建。Aura 有个人库 / 团队库之分，
  本项目没有团队概念，所以集合名简化为 `life_mind_kb_{kb_id}`。
- **落盘在 agent 本地**，不入 MinIO：文件只在本次会话的检索里被读，
  为它引入对象存储没有收益，反而多一个失败面。
- **建行 / 鉴权 / 限流都在 agent**：本项目没有业务 Java 层，前端只经网关直连 agent，
  所以归属校验一律 `user_id + conversation_id` 一起查（见 `_get_owned_kb`）。
- **删除只走页面按钮**，不给模型删除工具：文档是用户自己传的资料，
  模型误删的代价远高于它带来的便利。
- **清空对话记忆不动知识库**：资料与对话是两回事。
- **关联开关只切标志位**：关掉是「本会话暂时不用这些资料」，不是删除——文件与向量都保留，
  提示词与检索入口一起消失，随时可再打开。默认关联，老会话行为不变。
"""
import asyncio
import logging
import os
import uuid
from typing import List, Optional, Set, Tuple

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings import settings
from app.db.milvus.client import get_milvus_client
from app.db.mysql.entities import KbDocumentEntity, KnowledgeBaseEntity
from app.db.mysql.session import session_scope
from app.exception.exceptions import BusinessException
from app.rag.kb.collection import drop_kb_collection, ensure_kb_collection, kb_collection_name
from app.rag.kb.document_processor import document_processor
from app.rag.kb.embedding import embedding_kb_docs
from app.rag.kb.vector_store import store_kb_vectors
from app.schemas.web.kb import KbDocumentDto, KbInfoDto, KbOverviewDto
from app.schemas.web.result import Result
from app.services.v1.session_service import require_owned_conversation

logger = logging.getLogger(__name__)

# 与 document_processor 的能力边界一致；前端白名单也必须是这四种，
# 三处口径必须一样，否则会出现「前端允许传、后端解析不了」的静默失败
ALLOWED_EXTENSIONS = frozenset({"pdf", "docx", "txt", "md"})

# 读取上传流的分块大小：不一次性 read() 到内存，才能在超限时立刻停下
_UPLOAD_CHUNK = 1024 * 256

# 文档状态
STATUS_PROCESSING = 0
STATUS_READY = 1
STATUS_FAILED = 2

# 后台解析任务必须自己留引用：`create_task` 的返回值一旦被 GC，任务可能被取消，
# 表现为「文件一直停在解析中」。任务结束后由 done callback 从集合里摘掉。
_BACKGROUND_TASKS: Set[asyncio.Task] = set()


def _safe_display_name(raw: Optional[str]) -> str:
    """把浏览器给的文件名收敛成「能展示、能落盘」的形式。

    只取 basename：带路径的文件名（旧浏览器会传 C:\\Users\\x\\a.pdf）直接落盘会跳出目录。
    长度截到 255，与 kb_document.file_name 的列宽一致。
    """
    name = os.path.basename((raw or "").replace("\\", "/")).strip()
    if not name:
        name = "未命名文件"
    return name[:255]


def _ext_of(name: str) -> str:
    return os.path.splitext(name)[1].lower().lstrip(".")


async def _get_owned_kb(
        db: AsyncSession,
        user_id: int,
        conversation_id: int,
) -> Optional[KnowledgeBaseEntity]:
    """
    取该会话的知识库行；没有返回 None（不报错，懒创建的前提就是「可以还没有」）。

    查询条件带 user_id：只按 conversation_id 查的话，知道别人会话 id 就能读他的库。
    """
    query = select(KnowledgeBaseEntity).where(
        KnowledgeBaseEntity.conversation_id == conversation_id,
        KnowledgeBaseEntity.user_id == user_id,
        KnowledgeBaseEntity.deleted == 0,
    )
    return (await db.execute(query)).scalar_one_or_none()


async def _create_kb(db: AsyncSession, user_id: int, conversation: object) -> KnowledgeBaseEntity:
    """为会话建一条库行，并把 Milvus 集合建好。"""
    entity = KnowledgeBaseEntity(
        user_id=user_id,
        conversation_id=int(getattr(conversation, "id")),
        title=(getattr(conversation, "title", "") or "")[:255],
        document_count=0,
    )
    db.add(entity)
    await db.commit()
    await db.refresh(entity)

    # 集合建失败不该让库行悬空：删掉行并把异常抛给调用方，用户看到的是「上传失败」，
    # 而不是一个「有库、传什么都失败」的坏状态
    try:
        await ensure_kb_collection(kb_collection_name(entity.id))
    except Exception:
        await db.delete(entity)
        await db.commit()
        raise
    return entity


async def _ensure_kb(
        db: AsyncSession,
        user_id: int,
        conversation_id: int,
) -> KnowledgeBaseEntity:
    kb = await _get_owned_kb(db, user_id, conversation_id)
    if kb is not None:
        # 自愈：集合可能被人工清掉或 Milvus 重建过，每次拿到库都确认一次
        await ensure_kb_collection(kb_collection_name(kb.id))
        return kb

    conversation = await require_owned_conversation(user_id, conversation_id)
    return await _create_kb(db, user_id, conversation)


def _to_doc_dto(entity: KbDocumentEntity) -> KbDocumentDto:
    return KbDocumentDto.model_validate(entity)


async def _count_ready_documents(db: AsyncSession, kb_id: int) -> int:
    return int((await db.execute(
        select(func.count()).select_from(KbDocumentEntity).where(
            KbDocumentEntity.kb_id == kb_id,
            KbDocumentEntity.deleted == 0,
            KbDocumentEntity.status == STATUS_READY,
        )
    )).scalar_one())


async def _count_documents(db: AsyncSession, kb_id: int) -> int:
    """库里所有未删除的文件数（含解析中的）。

    上限与「能不能关联」都按这个数算：解析中的文件已经是用户的资料了，
    把它排除会让「刚传完想关联」被拒，也会让并发上传绕过数量上限。
    """
    return int((await db.execute(
        select(func.count()).select_from(KbDocumentEntity).where(
            KbDocumentEntity.kb_id == kb_id,
            KbDocumentEntity.deleted == 0,
        )
    )).scalar_one())


async def _document_alive(document_id: int) -> bool:
    """这一行还在、且没被软删。后台解析期间用户可能已经点了删除。"""
    async with session_scope() as db:
        row = (await db.execute(
            select(KbDocumentEntity).where(KbDocumentEntity.id == document_id)
        )).scalar_one_or_none()
        return row is not None and not row.deleted


async def _drop_doc_vectors(collection_name: str, document_id: int) -> None:
    """按 document_id 清掉已写入的向量。删除文件与后台任务收尾共用这一处。"""
    client = get_milvus_client()
    if not await client.has_collection(collection_name=collection_name):
        return
    await client.load_collection(collection_name=collection_name)
    await client.delete(collection_name=collection_name, filter=f"document_id=={int(document_id)}")


def _spawn_processing(
        document_id: int,
        abs_path: str,
        file_name: str,
        collection_name: str,
        user_id: int,
) -> None:
    """把解析 + 嵌入丢到后台，上传请求只等「落盘 + 建行」。

    用 create_task 而不是 FastAPI 的 BackgroundTasks：后者挂在响应之后，
    语义上仍是「这次请求的一部分」；而这里要的是请求先返回、解析独立跑完，
    前端才能在中间那段时间轮询到 status=0 的那一行。
    """
    task = asyncio.create_task(
        _process_document(document_id, abs_path, file_name, collection_name, user_id)
    )
    _BACKGROUND_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_TASKS.discard)


async def _process_document(
        document_id: int,
        abs_path: str,
        file_name: str,
        collection_name: str,
        user_id: int,
) -> None:
    """后台解析 → 嵌入 → 入 Milvus，最后把行从「解析中」改成「可用」或「失败」。

    任何一步失败都不抛给调用方（已经没有调用方在等了），而是把原因写进
    error_msg：用户需要看到「哪个文件为什么没进去」。
    """
    try:
        chunks = await document_processor(abs_path)
        # 解析可能要几十秒，这期间用户完全可能把这一行删掉。
        # 删完再写向量，就变成「文件没了、问起来还能答」，而且再也定位不到这些向量。
        if not await _document_alive(document_id):
            _remove_file_quietly(abs_path)
            logger.info("知识库文件在解析期间被删除，放弃入库：doc_id=%s", document_id)
            return
        rows = await embedding_kb_docs(chunks, document_id, file_name)
        await store_kb_vectors(rows, collection_name)
    except Exception as e:  # noqa: BLE001 - 解析/模型/向量库三段的异常都要落成用户看得懂的失败
        reason = _friendly_reason(str(e) or type(e).__name__)
        logger.error("知识库文件入库失败：user_id=%s doc_id=%s name=%s reason=%s",
                     user_id, document_id, file_name, reason, exc_info=True)
        async with session_scope() as db:
            row = (await db.execute(
                select(KbDocumentEntity).where(KbDocumentEntity.id == document_id)
            )).scalar_one_or_none()
            if row is not None and not row.deleted:
                row.status = STATUS_FAILED
                row.error_msg = reason[:500]
                kb = (await db.execute(
                    select(KnowledgeBaseEntity).where(KnowledgeBaseEntity.id == row.kb_id)
                )).scalar_one_or_none()
                if kb is not None:
                    kb.document_count = await _count_documents(db, kb.id)
            await db.commit()
        # 文件已经没用：删掉物理文件，只留记录说明「传过、失败了、为什么」
        _remove_file_quietly(abs_path)
        return

    async with session_scope() as db:
        row = (await db.execute(
            select(KbDocumentEntity).where(KbDocumentEntity.id == document_id)
        )).scalar_one_or_none()
        if row is None or row.deleted:
            # 向量刚写进去，行却被删了：把向量补删一次，别留下查得到却看不见的内容
            try:
                await _drop_doc_vectors(collection_name, document_id)
            except Exception:  # noqa: BLE001 - 收尾失败只记日志，不能把后台任务炸掉
                logger.error("清理已删除文档的向量失败：doc_id=%s", document_id, exc_info=True)
            _remove_file_quietly(abs_path)
            logger.info("知识库文件在写入期间被删除，已回收向量：doc_id=%s", document_id)
            return

        row.status = STATUS_READY
        row.chunk_count = len(rows)
        row.error_msg = None
        # 会话工厂是 autoflush=False：不先 flush，下面的 COUNT 在库里看到的仍是「处理中」
        await db.flush()
        kb = (await db.execute(
            select(KnowledgeBaseEntity).where(KnowledgeBaseEntity.id == row.kb_id)
        )).scalar_one_or_none()
        if kb is not None:
            kb.document_count = await _count_documents(db, kb.id)
        await db.commit()

    logger.info("知识库文件入库成功：user_id=%s doc_id=%s name=%s 块数=%s",
                user_id, document_id, file_name, len(rows))


def _remove_file_quietly(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


# 解析器的底层异常对用户没意义（"File is not a zip file"），能对上号的换成一句人话。
# 对不上号的原样透出：宁可难看，也不要把真正的原因藏掉。
_REASON_HINTS = (
    ("not a zip file", "文件损坏，或它并不是真正的 Word 文档（docx）"),
    ("badzipfile", "文件损坏，或它并不是真正的 Word 文档（docx）"),
    ("cannot open", "文件打不开，可能已损坏"),
    ("encrypted", "文件有密码保护，先解密再上传"),
)


def _friendly_reason(raw: str) -> str:
    low = raw.lower()
    for key, text in _REASON_HINTS:
        if key in low:
            return text
    return raw


async def reset_stale_processing() -> None:
    """启动时把上次进程遗留的「解析中」标成失败。

    后台任务是进程内的，进程一停就没了；不清的话这些行会永远停在解析中，
    前端一直转圈、永远等不到结果。宁可让用户重新传一次，也不要假装还在跑。
    """
    async with session_scope() as db:
        rows = (await db.execute(
            select(KbDocumentEntity).where(
                KbDocumentEntity.status == STATUS_PROCESSING,
                KbDocumentEntity.deleted == 0,
            )
        )).scalars().all()
        if not rows:
            return
        for row in rows:
            row.status = STATUS_FAILED
            row.error_msg = "服务重启，解析中断，请重新上传"
        kb_ids = {row.kb_id for row in rows}
        await db.flush()
        for kb_id in kb_ids:
            kb = (await db.execute(
                select(KnowledgeBaseEntity).where(KnowledgeBaseEntity.id == kb_id)
            )).scalar_one_or_none()
            if kb is not None:
                kb.document_count = await _count_documents(db, kb_id)
        await db.commit()
    logger.warning("已把 %s 个中断的解析任务标记为失败", len(rows))


async def list_kb_service(user_id: int, conversation_id: int) -> Result[KbOverviewDto]:
    """
    查本会话的知识库与文件列表。

    库还没建时返回 kb=None、空列表——「还没传过」是正常状态，不是 404。
    """
    await require_owned_conversation(user_id, conversation_id)

    async with session_scope() as db:
        kb = await _get_owned_kb(db, user_id, conversation_id)
        if kb is None:
            return Result.success(data=KbOverviewDto(kb=None, documents=[]))

        rows = (await db.execute(
            select(KbDocumentEntity)
            .where(KbDocumentEntity.kb_id == kb.id, KbDocumentEntity.deleted == 0)
            .order_by(KbDocumentEntity.id.desc())
        )).scalars().all()

        data = KbOverviewDto(
            kb=KbInfoDto(
                id=kb.id,
                conversation_id=kb.conversation_id,
                title=kb.title,
                document_count=kb.document_count,
                enabled=bool(getattr(kb, "enabled", 1)),
                collection_name=kb_collection_name(kb.id),
                create_time=getattr(kb, "create_time", None),
            ),
            documents=[_to_doc_dto(row) for row in rows],
        )
    return Result.success(data=data)


async def set_enabled_service(
        user_id: int,
        conversation_id: int,
        enabled: bool,
) -> Result[KbInfoDto]:
    """
    切换本会话知识库的关联状态。

    只改一个标志位，不动文件、不动向量：关掉是「暂时不用」，不是删除，
    随时可以再打开。因此不需要确认卡，也不需要删集合。

    库还没建（没传过文件）时报错而不是顺手建一个空库：
    「还没传资料」是正常状态，不该因为点了一下开关就多出一条空记录。
    """
    await require_owned_conversation(user_id, conversation_id)

    async with session_scope() as db:
        kb = await _get_owned_kb(db, user_id, conversation_id)
        if kb is None:
            raise BusinessException(message="至少上传一个文件后才能关联知识库", code=404)
        # 空库没有可检索的东西：只拦「打开」，关掉随时可以（已在关联中的空库允许解绑）
        if enabled and await _count_documents(db, kb.id) == 0:
            raise BusinessException(message="至少上传一个文件后才能关联知识库", code=400)
        kb.enabled = 1 if enabled else 0
        await db.commit()
        await db.refresh(kb)
        dto = KbInfoDto(
            id=kb.id,
            conversation_id=kb.conversation_id,
            title=kb.title,
            document_count=kb.document_count,
            enabled=bool(kb.enabled),
            collection_name=kb_collection_name(kb.id),
            create_time=getattr(kb, "create_time", None),
        )

    logger.info("知识库关联状态已切换：user_id=%s conversation_id=%s enabled=%s",
                user_id, conversation_id, enabled)
    return Result.success(
        data=dto,
        message="知识库已关联到本会话" if enabled else "已取消关联，文件仍然保留",
    )


async def upload_document_service(
        user_id: int,
        conversation_id: int,
        upload: UploadFile,
) -> Result[KbDocumentDto]:
    """
    上传一个文件到本会话的知识库：落盘 → 建行（status=0）→ 立刻返回 → 后台解析入库。

    **两段式**：请求里只做「落盘 + 建行」，解析与嵌入交给 `_process_document`。
    这样上传完成是秒级反馈，用户在列表里马上看到文件、看到「解析中」在转；
    解析结果（可用 / 失败原因）由前端轮询 `list_kb_service` 拿到。

    失败不抛 500，而是把行改成 status=2 并写 error_msg —— 用户需要看到
    「哪个文件为什么没进去」，抛异常只会得到一句笼统的「上传失败」。

    :param user_id: 网关注入的用户ID
    :param conversation_id: 目标会话，归属校验在这里做
    :param upload: multipart 文件
    :return: 刚建的文件记录（status=0，解析中）
    """
    file_name = _safe_display_name(upload.filename)
    ext = _ext_of(file_name)
    if ext not in ALLOWED_EXTENSIONS:
        raise BusinessException(message="只支持 pdf、docx、txt、md 四种格式", code=400)

    limit_bytes = settings.KB_MAX_FILE_MB * 1024 * 1024
    data = bytearray()
    while True:
        chunk = await upload.read(_UPLOAD_CHUNK)
        if not chunk:
            break
        data.extend(chunk)
        if len(data) > limit_bytes:
            raise BusinessException(
                message=f"文件超过 {settings.KB_MAX_FILE_MB}MB 上限，请拆分后再传", code=400
            )
    if not data:
        raise BusinessException(message="文件是空的，没有可入库的内容", code=400)

    await require_owned_conversation(user_id, conversation_id)

    async with session_scope() as db:
        kb = await _ensure_kb(db, user_id, conversation_id)

        existing = await _count_documents(db, kb.id)
        if existing >= settings.KB_MAX_DOCUMENTS:
            raise BusinessException(
                message=f"这个会话的知识库最多存 {settings.KB_MAX_DOCUMENTS} 个文件，请先删掉一些",
                code=400,
            )

        # 落盘：{root}/{user_id}/{uuid}.{ext}。用 uuid 而不是原文件名，
        # 避免同名覆盖、中文/特殊字符在 Windows 上的编码问题
        rel_dir = str(user_id)
        abs_dir = os.path.join(settings.KB_DOCUMENT_ROOT, rel_dir)
        os.makedirs(abs_dir, exist_ok=True)
        rel_path = os.path.join(rel_dir, f"{uuid.uuid4().hex}.{ext}")
        abs_path = os.path.join(settings.KB_DOCUMENT_ROOT, rel_path)
        with open(abs_path, "wb") as f:
            f.write(bytes(data))

        doc = KbDocumentEntity(
            kb_id=kb.id,
            user_id=user_id,
            file_name=file_name,
            file_path=rel_path,
            file_size=len(data),
            file_ext=ext,
            chunk_count=0,
            status=STATUS_PROCESSING,
        )
        db.add(doc)
        await db.flush()
        kb.document_count = await _count_documents(db, kb.id)
        await db.commit()
        await db.refresh(doc)

        document_id = doc.id
        collection_name = kb_collection_name(kb.id)
        dto = _to_doc_dto(doc)

    # 解析 + 嵌入交给后台任务：上传请求只等「落盘 + 建行」，前端立刻能看到那一行
    # （status=0 解析中），再轮询它什么时候可用。
    #
    # 之前是在请求里同步跑完才返回，10MB 文档要等两分钟：这期间用户会以为没传上、
    # 又点一次上传，而第二次请求正好撞上网关 503（实例心跳被长任务拖晚被剔除）。
    # 顺带一提，解析和嵌入本身都已经 await 到线程池/HTTP 上，所以后台跑不会堵事件循环。
    _spawn_processing(document_id, abs_path, file_name, collection_name, user_id)

    logger.info("知识库文件已接收，等待后台解析：user_id=%s doc_id=%s name=%s",
                user_id, document_id, file_name)
    return Result.success(data=dto, message="已上传，正在解析")


async def delete_document_service(
        user_id: int,
        conversation_id: int,
        document_id: int,
) -> Result[None]:
    """
    删除知识库里的一个文件：先删向量，再软删行，最后删物理文件。

    顺序不能反：先软删行的话，Milvus 删失败就永远找不到这条记录了（行已经被过滤掉），
    向量却还在被检索到——表现为「文件删了，问起来还能答」。
    """
    async with session_scope() as db:
        kb = await _get_owned_kb(db, user_id, conversation_id)
        if kb is None:
            raise BusinessException(message="这个会话还没有知识库", code=404)

        row = (await db.execute(
            select(KbDocumentEntity).where(
                KbDocumentEntity.id == document_id,
                KbDocumentEntity.kb_id == kb.id,
                KbDocumentEntity.user_id == user_id,
                KbDocumentEntity.deleted == 0,
            )
        )).scalar_one_or_none()
        if row is None:
            raise BusinessException(message="文件不存在或已删除", code=404)

        kb_id = kb.id
        abs_path = os.path.join(settings.KB_DOCUMENT_ROOT, row.file_path)

    collection_name = kb_collection_name(kb_id)
    client = get_milvus_client()
    try:
        if await client.has_collection(collection_name=collection_name):
            await client.load_collection(collection_name)
            await client.delete(collection_name=collection_name, filter=f"document_id=={int(document_id)}")
    except Exception:
        # 向量删不掉不能阻止行删除吗？不能反过来：行删了向量就再也定位不到。
        # 这里如实报错，让用户重试（幂等：再删一次会走同样的路径）
        logger.error("删除知识库文件向量失败：doc_id=%s collection=%s",
                     document_id, collection_name, exc_info=True)
        raise BusinessException(message="删除失败，请稍后重试", code=500)

    async with session_scope() as db:
        row = (await db.execute(
            select(KbDocumentEntity).where(KbDocumentEntity.id == document_id)
        )).scalar_one_or_none()
        if row is not None:
            row.deleted = 1
        # 同 ready 分支：autoflush=False，不先 flush 的话下面的 COUNT 仍把刚删的行算进去
        await db.flush()
        kb = (await db.execute(
            select(KnowledgeBaseEntity).where(KnowledgeBaseEntity.id == kb_id)
        )).scalar_one_or_none()
        if kb is not None:
            kb.document_count = await _count_documents(db, kb.id)
        await db.commit()

    try:
        os.remove(abs_path)
    except OSError:
        pass

    logger.info("知识库文件已删除：user_id=%s conversation_id=%s doc_id=%s",
                user_id, conversation_id, document_id)
    return Result.success(message="文件已删除")


async def clear_kb_service(user_id: int, conversation_id: int) -> Result[None]:
    """
    清空本会话的知识库：删集合 → 软删全部文件行 → 软删库行 → 删落盘目录。

    与「删除会话记忆」完全独立：那个清的是对话，这个清的是资料。
    """
    async with session_scope() as db:
        kb = await _get_owned_kb(db, user_id, conversation_id)
        if kb is None:
            return Result.success(message="这个会话还没有知识库")

        kb_id = kb.id
        abs_dir = os.path.join(settings.KB_DOCUMENT_ROOT, str(user_id))

    await drop_kb_collection(kb_collection_name(kb_id))

    async with session_scope() as db:
        rows = (await db.execute(
            select(KbDocumentEntity).where(
                KbDocumentEntity.kb_id == kb_id,
                KbDocumentEntity.deleted == 0,
            )
        )).scalars().all()
        for row in rows:
            row.deleted = 1
            try:
                os.remove(os.path.join(settings.KB_DOCUMENT_ROOT, row.file_path))
            except OSError:
                pass

        kb = (await db.execute(
            select(KnowledgeBaseEntity).where(KnowledgeBaseEntity.id == kb_id)
        )).scalar_one_or_none()
        if kb is not None:
            kb.deleted = 1
            kb.document_count = 0
        await db.commit()

    logger.info("知识库已清空：user_id=%s conversation_id=%s 文件数=%s",
                user_id, conversation_id, len(rows))
    return Result.success(message="知识库已清空")


async def resolve_read_target(user_id: int, conversation_id: int) -> Optional[Tuple[int, str, int]]:
    """
    给检索工具用：取「该查哪个集合、里面有多少可用块」。

    只返回可用文件（status=1）且块数大于 0 的库；否则视为「没有可查的内容」，
    让工具回一句「知识库里还没有能用的文件」，而不是去 load 一个空集合。

    :return: (kb_id, collection_name, 总块数)；没有可查内容时为 None
    """
    try:
        async with session_scope() as db:
            kb = await _get_owned_kb(db, user_id, conversation_id)
            # 未关联就当作没有知识库：文件还在，但不参与本会话的检索
            if kb is None or not getattr(kb, "enabled", 1):
                return None

            ready = (await db.execute(
                select(
                    func.count(),
                    func.coalesce(func.sum(KbDocumentEntity.chunk_count), 0),
                ).select_from(KbDocumentEntity).where(
                    KbDocumentEntity.kb_id == kb.id,
                    KbDocumentEntity.deleted == 0,
                    KbDocumentEntity.status == STATUS_READY,
                )
            )).one()
    except Exception:
        logger.warning("查询知识库检索目标失败：user_id=%s conversation_id=%s",
                       user_id, conversation_id, exc_info=True)
        return None

    file_count, chunk_count = int(ready[0] or 0), int(ready[1] or 0)
    if file_count <= 0 or chunk_count <= 0:
        return None

    return kb.id, kb_collection_name(kb.id), chunk_count


async def is_kb_linked(user_id: int, conversation_id: int) -> bool:
    """
    区分「未关联」与「关联了但没有可用文件」——两者对模型的话术不同：
    前者告诉用户去面板打开关联，后者如实说还没有能查的文件。
    """
    try:
        async with session_scope() as db:
            kb = await _get_owned_kb(db, user_id, conversation_id)
            return kb is not None and bool(getattr(kb, "enabled", 1))
    except Exception:
        logger.warning("查询知识库关联状态失败：user_id=%s conversation_id=%s",
                       user_id, conversation_id, exc_info=True)
        return False


async def kb_context_text(user_id: int, conversation_id: int) -> str:
    """
    渲染「本会话有知识库」这段提示词文本，供 gate / planner / 执行层判断。

    与「有没有库」分开看关联状态：**没库 / 没可用文件才返回空串**，
    有库但未关联时仍然返回文本，只是把状态写清楚。口径与联网搜索一致——
    `web_search` 也不因为开关关着就从工具列表里消失，而是执行时判断、给一句提示；
    这里同理：gate 仍然知道「这个会话有资料」，是否真能检索由执行层和工具判断，
    避免模型因为完全看不见知识库而凭常识编答案。

    取不到库（库还没建）属正常状态，不记错误；真正的异常也只记 warn 并返回空串：
    提示词增强失败不该阻断整轮对话。

    :return: 可直接拼进 system prompt 的文本；没有库或没有可用文件时为空串
    """
    try:
        async with session_scope() as db:
            kb = await _get_owned_kb(db, user_id, conversation_id)
            if kb is None:
                return ""
            # 在会话内取值，别把 ORM 实体带到 session 外（属性可能已过期）
            enabled = bool(getattr(kb, "enabled", 1))

            names: List[Tuple[str, int]] = [
                (row.file_name, row.chunk_count)
                for row in (await db.execute(
                    select(KbDocumentEntity)
                    .where(
                        KbDocumentEntity.kb_id == kb.id,
                        KbDocumentEntity.deleted == 0,
                        KbDocumentEntity.status == STATUS_READY,
                    )
                    .order_by(KbDocumentEntity.id)
                )).scalars().all()
            ]
    except Exception:
        logger.warning("装配知识库上下文失败：user_id=%s conversation_id=%s",
                       user_id, conversation_id, exc_info=True)
        return ""

    if not names:
        return ""

    # 只列前 10 个文件名：文件多的时候列表会把提示词撑长，而模型只需要知道「有什么」
    shown = "、".join(f"《{name}》" for name, _ in names[:10])
    more = f" 等 {len(names)} 个文件" if len(names) > 10 else ""
    if not enabled:
        # 未关联：能力仍然告诉模型（gate 才不会把它当闲聊），但状态写清楚，
        # 工具会返回「未关联」，由模型转告用户去面板打开。
        return (f"本会话有知识库但当前未关联（对话里不会检索），文件有：{shown}{more}。"
                f"用户要查这些资料时，如实说明尚未关联、需要到知识库面板打开关联。")
    return f"本会话已关联知识库，里面有：{shown}{more}。"
