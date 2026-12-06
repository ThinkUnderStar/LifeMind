"""会话知识库检索（内置工具，不属于任何插件）。

和 `recall_memory` 是同一类东西：都只查「当前这个会话」的时间线，
身份与目标都从运行时 config 取，模型只负责给一句检索语。

与 `recall_memory` 的差别（决定了它们是两个工具而不是一个带参数的）：
- 数据源不同：那个查会话记忆集合（用户与 AI 说过的话），这个查用户上传的文档；
- 结果形态不同：那个只回纯文本片段，这个要带「哪份文件、第几页、哪一章」才有意义；
- 语义不同：问「之前说的」和问「文档里写的」是两类诉求，混成一个工具后
  模型会用一个参数猜来猜去，检索目标错一次，整轮回答就废了。

集合名不接受模型输入：由 `resolve_read_target` 从会话反查，
避免模型被诱导成「去查别人的库」（Aura 的 `kbs_name` 参数就是这个风险面）。
"""
import logging

from langchain_core.documents import Document
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.rag.kb.rag_flow import kb_ask
from app.services.v1 import knowledge_base_service

logger = logging.getLogger(__name__)


def _documents_to_str(documents: list[Document]) -> str:
    """把检索结果拼成带出处的纯文本：文件名 + 页码 + 章节，再跟正文。

    Aura 只拼正文，模型分不清「这份 PDF 第 3 页写的」还是「另一份文档里的」；
    知识库天然是多文档混检，出处必须跟着正文走，否则引用会串。
    """
    blocks: list[str] = []
    for doc in documents:
        content = (doc.page_content or "").strip()
        if not content:
            continue

        name = str(doc.metadata.get("document_name") or "未命名文档")
        label = f"《{name}》"
        page = doc.metadata.get("page")
        if isinstance(page, int) and page > 0:
            label += f" 第{page}页"
        heading = str(doc.metadata.get("heading_path") or "").strip()
        if heading:
            label += f" {heading}"

        blocks.append(f"【{label}】\n{content}")

    return "\n\n".join(blocks)


@tool(name_or_callable="search_knowledge_base")
async def search_knowledge_base(query: str, config: RunnableConfig) -> str:
    """
    检索本会话知识库里用户上传的资料，用来回答「文档里怎么说的」这类问题。

    什么时候该用：用户问的答案在**他自己上传的文件**里——简历、报告、说明书、
    合同、论文、笔记。典型说法：「我传的那份简历里写了什么」「这份合同怎么约定的」
    「我的方案里第三步是什么」「文档里有没有提到报销标准」。

    什么时候不该用：
    - 问的是本会话聊过的内容——那是回忆工具，不是知识库；
    - 问的是跨会话的长期信息（身份、偏好、长期状况）——那是长期记忆；
    - 闲聊、或答案常识就能答，不必翻文档。

    只查【当前会话】绑定的知识库；取不到别的会话或别人的文件。没关联时会提示用户去面板打开。
    找不到相关内容就如实说没找到，
    不要根据文件名或常识编造文档内容。

    :param query: 要检索的内容，用一句完整的话描述你想从文档里找什么，
                  例如「合同里约定的付款比例和账期」；不要写文件名以外的身份或会话编号
    """
    configurable = (config or {}).get("configurable") or {}
    user_id = configurable.get("user_id")
    conversation_id = configurable.get("conversation_id") or configurable.get("thread_id")
    if user_id is None or user_id == "" or conversation_id is None:
        logger.error("知识库工具缺少身份或会话：configurable=%s", configurable)
        return "未取到当前会话信息，无法检索知识库。"

    question = (query or "").strip()
    if not question:
        return "检索内容为空，没有查询知识库。"

    try:
        # 先分清「没关联」和「关联了但还没可用文件」：前者要引导用户去面板打开开关，
        # 后者只是如实说明资料还没准备好，话术不能混。
        if not await knowledge_base_service.is_kb_linked(user_id, conversation_id):
            return "当前会话没有关联知识库；如果要用上传的资料，请到知识库面板打开关联。"
        target = await knowledge_base_service.resolve_read_target(user_id, conversation_id)
    except Exception:
        logger.error("解析知识库目标失败：conversation_id=%s", conversation_id, exc_info=True)
        return "检索知识库时出错了，暂时取不到内容。"

    if target is None:
        return "当前会话的知识库里还没有可检索的文件。"

    _kb_id, collection_name, _chunks = target
    try:
        documents = await kb_ask(question, collection_name)
    except Exception:
        # 检索失败不该让整条任务失败：模型拿到可读提示后仍能给出部分回答或说明情况
        logger.error("知识库检索失败：collection=%s query_len=%s",
                     collection_name, len(question), exc_info=True)
        return "检索知识库时出错了，暂时取不到这部分内容。"

    text = _documents_to_str(documents)
    if not text:
        return "知识库里没有找到与这个问题相关的内容。"

    logger.info("知识库工具命中：collection=%s query_len=%s 片段=%s",
                collection_name, len(question), len(documents))
    return text
