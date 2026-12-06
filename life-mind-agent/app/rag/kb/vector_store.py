"""知识库向量入库。

只负责写入，不负责建表（建集合是 collection.py 的事）也不负责落 MySQL 行
（那是 knowledge_base_service 的事）。这样「解析失败」「嵌入失败」「Marshal 失败」
三个阶段的异常能分别定位，而不是笼统地报「上传失败」。
"""
import logging
from typing import Dict, List

from app.db.milvus.client import get_milvus_client

logger = logging.getLogger(__name__)


async def store_kb_vectors(rows: List[Dict], collection_name: str) -> None:
    """
    批量写入知识库集合。

    :param rows: embedding_kb_docs 的产出，字段必须与集合 schema 完全一致
    :param collection_name: 目标集合
    :return: None
    """
    if not rows:
        return

    # insert 是批量接口：整表一次写，逐条循环会在每行产生一次 RPC
    await get_milvus_client().insert(collection_name=collection_name, data=rows)
    logger.info("知识库向量写入完成：collection=%s 条数=%s", collection_name, len(rows))
