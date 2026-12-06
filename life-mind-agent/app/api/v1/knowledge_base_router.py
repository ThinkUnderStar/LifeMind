"""会话知识库接口：查列表、上传、删单个文件、清空。

四个接口都走 agent 的 `/v1`，不新增网关路由（网关按 `/life-mind/agent/**` 前缀整体转发，
且 JWT 过滤器只校验请求头、不读请求体，multipart 能原样透传）。

**不提供「问知识库」接口**：检索是 agent 的任务链能力（`search_knowledge_base` 工具），
由 graph 内部调用；单独暴露一个 HTTP 检索口等于绕过 gate 与确认链，
还会把「这次查了哪些片段」这类信息复制一份到前端。

**不提供删除工具给模型**：文档是用户自己传的资料，删除只走页面上的按钮。
"""
from fastapi import APIRouter, Depends, File, Form, Query, UploadFile

from app.api.v1.deps import current_user_id
from app.schemas.web.kb import KbDocumentDto, KbInfoDto, KbOverviewDto
from app.schemas.web.result import Result
from app.services.v1 import knowledge_base_service

kb_router = APIRouter(prefix="/kb", tags=["KnowledgeBase"])


@kb_router.get("/documents")
async def list_documents(
        conversation_id: int = Query(..., description="会话ID；一个会话一个知识库"),
        user_id: int = Depends(current_user_id),
) -> Result[KbOverviewDto]:
    """
    查本会话的知识库与文件列表。

    还没上传过文件时返回 kb=null、空列表：前端据此显示空态，
    而不是把「还没有库」当成错误。
    """
    return await knowledge_base_service.list_kb_service(user_id, conversation_id)


@kb_router.put("/enabled")
async def set_enabled(
        conversation_id: int = Query(..., description="会话ID"),
        enabled: bool = Query(..., description="true-关联到本会话；false-取消关联但保留文件"),
        user_id: int = Depends(current_user_id),
) -> Result[KbInfoDto]:
    """
    切换本会话知识库的关联状态。

    只翻一个标志位，不碰文件和向量：关掉后对话里不再用这些资料，
    面板上的文件还在，随时可以再打开。库还没建时返回 404。
    """
    return await knowledge_base_service.set_enabled_service(user_id, conversation_id, enabled)


@kb_router.post("/upload")
async def upload_document(
        conversation_id: int = Form(..., description="会话ID"),
        file: UploadFile = File(..., description="pdf / docx / txt / md，单个文件"),
        user_id: int = Depends(current_user_id),
) -> Result[KbDocumentDto]:
    """
    上传一个文件到本会话的知识库。

    同步返回入库结果：成功是 status=1 的记录（含块数），失败是 status=2 + error_msg。
    失败仍返回 code=200 —— 这是「文件没进去」，不是「请求出错」，
    前端需要在列表里显示那一行失败状态，用异常就只剩一句 toast。

    格式与大小校验失败走 400（那才是请求本身不合法），
    例如传 .xlsx、超过 30MB、空文件。
    """
    return await knowledge_base_service.upload_document_service(user_id, conversation_id, file)


@kb_router.delete("/document/{document_id}")
async def delete_document(
        document_id: int,
        conversation_id: int = Query(..., description="会话ID"),
        user_id: int = Depends(current_user_id),
) -> Result[None]:
    """
    从知识库里删掉一个文件（向量 + 行 + 物理文件一起清）。

    先删向量再删行：行一旦软删，向量就再也定位不到，
    表现为「文件删了，问起来还能答」。
    """
    return await knowledge_base_service.delete_document_service(user_id, conversation_id, document_id)


@kb_router.delete("/all")
async def clear_knowledge_base(
        conversation_id: int = Query(..., description="会话ID"),
        user_id: int = Depends(current_user_id),
) -> Result[None]:
    """
    清空本会话的知识库（删整个集合与全部文件）。

    与 `DELETE /chat/memory/{conversation_id}` 是两件事：
    那个清对话记忆，这个清用户上传的资料。
    """
    return await knowledge_base_service.clear_kb_service(user_id, conversation_id)
