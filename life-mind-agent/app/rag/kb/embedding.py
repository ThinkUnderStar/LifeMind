"""知识库文档的向量化。

与 `app.rag.memory.embedding` 的差别：那边把切块自带的 metadata 直接展开进行数据，
这里必须显式拼成集合 schema 里的五列（text / vector / document_id / document_name / metadata），
其中 metadata 是 JSON 字符串——切块阶段的 chunk_index / page / heading_path 都塞在里面，
检索回来由 rag_flow 反序列化后用于邻近合并和溯源。

为什么 metadata 不拆成独立列：Milvus 的动态字段不能带索引、也不参与过滤，
而这些值只用于「命中之后展示与合并」，拆列反而要改 schema 并受列数上限约束，
与 Aura 保持同一套结构最省事。
"""
import json
import logging
from typing import Dict, List

from langchain_core.documents import Document

from app.component_manager.rag_component import CacheEmbeddingManager

logger = logging.getLogger(__name__)


async def embedding_kb_docs(
        docs: List[Document],
        document_id: int,
        document_name: str,
) -> List[Dict]:
    """
    把切好的文档块批量转成可写入 Milvus 的行。

    :param docs: document_processor 的产出，metadata 里应带 chunk_index 等溯源字段
    :param document_id: 所属 kb_document 的主键，删除文档时按它过滤
    :param document_name: 展示用文件名（带扩展名），检索结果里直接引用
    :return: 每项形如 {"text","vector","document_id","document_name","metadata"}
    """
    cache_embeddings = CacheEmbeddingManager.get_cache_embeddings()
    # 整批一次请求：逐条 aembed_query 会把 N 次网络往返变成 N 倍耗时
    vectors = await cache_embeddings.aembed_documents([doc.page_content for doc in docs])

    rows: List[Dict] = []
    for i, vector in enumerate(vectors):
        rows.append(
            {
                "text": docs[i].page_content,
                "vector": vector,
                "document_id": int(document_id),
                "document_name": document_name[:255],
                # ensure_ascii 保持与原结构一致（True）：document_processor 的 _fit_metadata
                # 就是按 6 字节/汉字的膨胀预算算的，这里改成 False 会让字节数对不上
                "metadata": json.dumps(docs[i].metadata),
            }
        )

    logger.info("知识库向量化完成：document_id=%s name=%s 块数=%s",
                document_id, document_name, len(rows))
    return rows
