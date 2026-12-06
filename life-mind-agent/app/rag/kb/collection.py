"""知识库集合的建 / 删。

与 Aura 的差别只有一处：集合名由本项目的规则生成（`life_mind_kb_{kb_id}`），
schema 与索引参数逐字照搬——两边的嵌入模型、维度、度量都一致（2560 / COSINE），
索引类型必须跟着变，否则检索分数口径会不一致。

不把建集合放进 `embedding` / `vector_store`：那两个函数每次上传都会被调用，
放进去等于每次都要判一次「集合在不在」，而「什么时候建库」是业务决定
（本项目是首个文件上传时懒创建），属于服务层的职责。
"""
import logging

from pymilvus import CollectionSchema, DataType, FieldSchema
# IndexParams 不在 pymilvus 顶层：2.6 只从 milvus_client 子模块导出（与 nodes.py 同一写法）
from pymilvus.milvus_client import IndexParams

from app.core.settings import settings
from app.db.milvus.client import get_milvus_client

logger = logging.getLogger(__name__)

# 集合名前缀。完整名 = {前缀}_{kb_id}，kb_id 是 MySQL 里 knowledge_base 的主键。
# 一个会话一个库，但集合按 kb 主键命名而不是会话 id：会话删了重建、库重建，
# 集合名仍然唯一，不会出现「新库写到旧集合里」。
KB_COLLECTION_PREFIX = "life_mind_kb"

# 与 document_processor 的 _fit_text / _fit_metadata 一一对应：
# 那两处按 4000 / 2000 字节截断，就是给这两个 max_length 留的余量
_TEXT_MAX_LENGTH = 4096
_METADATA_MAX_LENGTH = 2048
_DOCUMENT_NAME_MAX_LENGTH = 255


def kb_collection_name(kb_id: int) -> str:
    """知识库对应的 Milvus 集合名。"""
    return f"{KB_COLLECTION_PREFIX}_{int(kb_id)}"


async def ensure_kb_collection(collection_name: str) -> bool:
    """
    确保集合存在，不存在就按固定 schema 建好并建索引。

    :param collection_name: 集合名（由 kb_collection_name 生成，不要传用户输入）
    :return: True-本次新建，False-已存在
    """
    client = get_milvus_client()
    if await client.has_collection(collection_name=collection_name):
        return False

    fields = [
        FieldSchema(name="id", dtype=DataType.INT64, is_primary=True, auto_id=True),
        FieldSchema(name="text", dtype=DataType.VARCHAR, max_length=_TEXT_MAX_LENGTH),
        FieldSchema(name="vector", dtype=DataType.FLOAT_VECTOR, dim=settings.MILVUS_DIMENSION),
        FieldSchema(name="document_id", dtype=DataType.INT64),
        FieldSchema(name="document_name", dtype=DataType.VARCHAR, max_length=_DOCUMENT_NAME_MAX_LENGTH),
        FieldSchema(name="metadata", dtype=DataType.VARCHAR, max_length=_METADATA_MAX_LENGTH),
    ]
    schema = CollectionSchema(fields, description="会话知识库文档向量集合")

    await client.create_collection(collection_name=collection_name, schema=schema)

    # 必须 COSINE：CosineTopKRetriever 的阈值语义建立在「原始分数就是余弦」上，
    # 换成 L2/IP 会让阈值方向或量纲错位（retriever 里只对非相似度度量做了降级保护）
    index_params = IndexParams()
    index_params.add_index(
        field_name="vector",
        index_type="IVF_FLAT",
        metric_type="COSINE",
        params={"nlist": 128},
    )
    await client.create_index(collection_name=collection_name, index_params=index_params)

    logger.info("知识库集合已创建：collection=%s dim=%s", collection_name, settings.MILVUS_DIMENSION)
    return True


async def drop_kb_collection(collection_name: str) -> bool:
    """
    删除集合（知识库清空时用）。

    先判存在再删，并且吞掉 release 失败：集合可能因为并发检索还在 loaded 状态，
    release 抛错时 drop 仍然应当继续——「删不掉」比「释放失败」严重得多。

    :param collection_name: 集合名
    :return: True-确实删了，False-本来就不存在
    """
    client = get_milvus_client()
    if not await client.has_collection(collection_name=collection_name):
        return False

    try:
        await client.release_collection(collection_name=collection_name)
    except Exception as e:  # noqa: BLE001 - 没 load 过的集合释放会报错，属正常
        logger.info("释放知识库集合失败（可忽略）：collection=%s %s: %s",
                    collection_name, type(e).__name__, e)

    await client.drop_collection(collection_name=collection_name)
    logger.info("知识库集合已删除：collection=%s", collection_name)
    return True
