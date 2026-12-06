"""知识库检索链路：多查询召回 → 阈值过滤 → 精排 → 邻近块合并 → 截断。

逐字沿用 Aura 11 月重构后的分层口径，只把「组件从哪来」换成本项目的管理器
（Nacos 热更新要能生效）与已装的 langchain_community Milvus：

- 阈值直接比 Milvus 返回的原始分数（COSINE 下就是余弦），不经过 langchain 的换算；
- 精排用 RerankManager（构建期缺依赖已降级为原序，这里再兜运行期推理异常）；
- 邻近块合并把同文档同章节里 chunk_index 相邻的块拼回去，补全被切块切断的上下文；
- metadata 是 JSON 字符串，召回后必须展开才能用于合并与溯源。
"""
import json
import logging
import re
from typing import Dict, List, Optional, Tuple

from langchain_classic.retrievers import MultiQueryRetriever
from langchain_community.vectorstores.milvus import Milvus
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever

from app.component_manager.rag_component import (
    CacheEmbeddingManager,
    MultiQueryLlmManager,
    RerankManager,
)
from app.core.settings import settings
from app.db.milvus.client import get_milvus_client
from app.rag.retriever import CosineTopKRetriever

logger = logging.getLogger(__name__)

# 块正文前缀形如「【文档名 > 章节】」，合并相邻块时要先剥掉，否则拼接后中间夹一堆前缀
_PREFIX_PATTERN = re.compile(r"^【[^\n]*】\n?")


def _strip_prefix(text: str) -> str:
    return _PREFIX_PATTERN.sub("", text, count=1)


def _build_vector_store(collection_name: str) -> Milvus:
    """
    构造同步 Milvus 实例（只用于检索，写入走 AsyncMilvusClient）。

    connection_args 用 user / password 而不是 token：这是本项目踩过的坑——
    用 token 时 user 为空，langchain 会复用进程里那条 async 连接，
    同步调用拿到 coroutine 直接崩（见 app/rag/rag_flow.py 的同段注释）。
    """
    user, _, password = settings.MILVUS_TOKEN.partition(":")
    return Milvus(
        embedding_function=CacheEmbeddingManager.get_cache_embeddings(),
        collection_name=collection_name,
        text_field="text",
        vector_field="vector",
        connection_args={
            "uri": settings.MILVUS_URI,
            "user": user,
            "password": password,
            "db_name": settings.MILVUS_DB_NAME,
        },
    )


def _normalize_metadata(docs: List[Document]) -> List[Document]:
    """
    把 collection 里存的 metadata JSON 字符串展开成扁平字段。

    没有这一步，邻近合并读不到 chunk_index（永远是 None），
    同文档的所有块会被当成「各自独立」而失去合并机会；溯源也拿不到页码。
    """
    for doc in docs:
        raw = doc.metadata.get("metadata")
        if isinstance(raw, str):
            try:
                inner = json.loads(raw)
            except (ValueError, TypeError):
                continue
            if isinstance(inner, dict):
                doc.metadata.pop("metadata", None)
                for key, value in inner.items():
                    doc.metadata.setdefault(key, value)
    return docs


def _concat_with_overlap(head: str, tail: str, max_overlap: int = 200) -> str:
    """
    拼接两块时消掉切块 overlap 造成的重复部分（从最长可能重叠往下试）。

    下限取 4 个字符：太少（如单个句号）容易把恰好同尾的无关内容误判成重叠。
    """
    limit = min(len(head), len(tail), max_overlap)
    for size in range(limit, 3, -1):
        if head.endswith(tail[:size]):
            return head + tail[size:]
    return head + "\n" + tail


def _merge_neighbors(docs: List[Document], max_chars: int) -> List[Document]:
    """
    合并同一文档、同一章节中相邻（chunk_index 相差不超过 1）的块。

    精排返回的往往是零散块，完整上下文常在被切开的邻居里；拼接后按各组在原结果中的
    最好名次重排，保证相关性顺序不被打乱。老数据没有 chunk_index 时让它们各自成组，
    避免被默认值 0 误判成「全都相邻」而拼成一大段。
    """
    order = {id(doc): i for i, doc in enumerate(docs)}
    groups: Dict[Tuple[str, str, str], List[Document]] = {}
    for doc in docs:
        name = str(doc.metadata.get("document_name") or "")
        heading = str(doc.metadata.get("heading_path") or "")
        index = doc.metadata.get("chunk_index")
        suffix = "" if isinstance(index, int) else f"#{id(doc)}"
        groups.setdefault((name, heading, suffix), []).append(doc)

    merged: List[Document] = []
    for _, group in groups.items():
        group.sort(key=lambda d: (d.metadata.get("chunk_index", 0), order[id(d)]))
        current = group[0]
        first_rank = order[id(current)]
        last_index = current.metadata.get("chunk_index", 0)

        for doc in group[1:]:
            index = doc.metadata.get("chunk_index", 0)
            body = _strip_prefix(doc.page_content)
            if index - last_index <= 1 and len(current.page_content) + len(body) <= max_chars:
                current.page_content = _concat_with_overlap(
                    current.page_content.rstrip(), body.strip()
                )
                last_index = index
            else:
                current.metadata["_rank"] = first_rank
                merged.append(current)
                current, first_rank, last_index = doc, order[id(doc)], index

        current.metadata["_rank"] = first_rank
        merged.append(current)

    merged.sort(key=lambda d: d.metadata.pop("_rank", 0))
    return merged


async def _fallback_similarity(question: str, vector_store: Milvus) -> List[Document]:
    """
    兜底：阈值把候选全部筛掉时，退回纯相似度检索，取最相近的若干切片。

    本项目默认关闭（RETRIEVE_FALLBACK_ON_EMPTY=False），与 Aura 的开启状态不同：
    知识库场景下「硬答」的代价比「说没找到」高，用户能看到自己传了什么，
    给无关片段反而会让他以为文档里写了。
    """
    logger.info("知识库阈值过滤后无候选，兜底为纯相似度检索 k=%d",
                settings.RETRIEVE_FALLBACK_TOP_K)
    retriever = vector_store.as_retriever(
        search_type="similarity",
        search_kwargs={"k": settings.RETRIEVE_FALLBACK_TOP_K},
    )
    return await retriever.ainvoke(question)


async def _search(question: str, collection_name: str) -> List[Document]:
    vector_store = _build_vector_store(collection_name)

    retriever = CosineTopKRetriever(
        store=vector_store,
        k=settings.RETRIEVE_TOP_K,
        threshold=settings.RETRIEVE_SCORE_THRESHOLD,
    )

    # 查询解构：一个自然语言问题展开成多个检索视角，提升同义表述的召回。
    # 变体生成属可选增强，失败必须降级为单查询，否则一次改写异常会让整条检索挂掉
    try:
        candidates = await MultiQueryRetriever.from_llm(
            retriever=retriever,
            llm=MultiQueryLlmManager.get_multi_query_llm(),
        ).ainvoke(question)
    except Exception as e:  # noqa: BLE001
        logger.warning("知识库多查询扩展失败，降级为单查询：%s: %s", type(e).__name__, e)
        candidates = await retriever.ainvoke(question)

    if not candidates and settings.RETRIEVE_FALLBACK_ON_EMPTY:
        candidates = await _fallback_similarity(question, vector_store)

    candidates = _normalize_metadata(candidates)
    logger.info("知识库召回候选 %d 条 collection=%s", len(candidates), collection_name)
    if not candidates:
        return []

    # 精排：交叉编码器逐条重打分，只保留 RERANKER_TOP_N 条。
    # 运行期推理失败（权重损坏 / CUDA 异常）降级为向量原序，不能让增强环节拖垮整轮任务
    try:
        compressed = await RerankManager.get_reranker().acompress_documents(candidates, question)
    except Exception as e:  # noqa: BLE001
        logger.warning("知识库精排推理失败，降级为向量原序：%s: %s", type(e).__name__, e)
        compressed = candidates[: settings.RERANKER_TOP_N]

    # 邻近合并：上限设为 3 倍块长，避免拼成一大坨稀释相关性
    if settings.KB_NEIGHBOR_MERGE:
        compressed = _merge_neighbors(compressed, max_chars=settings.SPLIT_CHUNK_SIZE * 3)

    return compressed[: settings.RETRIEVE_FINAL_TOP_K]


async def kb_ask(question: str, collection_name: str) -> List[Document]:
    """
    检索某个知识库：返回最多 RETRIEVE_FINAL_TOP_K 条块。

    集合不存在时返回空列表而不是抛错：会话可能还没传过任何文件，
    这时「知识库里没有内容」是最准确的回答，不该让工具调用变成异常。

    :param question: 用户的问题（由模型改写或原样给出）
    :param collection_name: 集合名，由 kb_collection_name(kb_id) 生成
    :return: 召回结果，可能为空
    """
    milvus_client = get_milvus_client()
    if not await milvus_client.has_collection(collection_name=collection_name):
        logger.info("知识库检索跳过：集合不存在 collection=%s", collection_name)
        return []

    # 不 release：检索与上传写入可能并发，释放会让正在写入的集合落回 unloaded 状态。
    # 真正需要释放的时机只有删库（collection.drop_kb_collection 里已处理）。
    await milvus_client.load_collection(collection_name)

    try:
        result = await _search(question, collection_name)
    except Exception:
        logger.error("知识库检索失败 collection=%s", collection_name, exc_info=True)
        raise

    logger.info("知识库检索完成 collection=%s 返回 %d 条", collection_name, len(result))
    return result
