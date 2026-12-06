from fastapi import APIRouter

from app.api.v1.chat_router import chat_router
from app.api.v1.internal_router import internal_router
from app.api.v1.knowledge_base_router import kb_router
from app.api.v1.session_router import session_router

api_v1_router = APIRouter(prefix="/v1")

# 注册agent路由
api_v1_router.include_router(chat_router)
# 注册会话管理路由
api_v1_router.include_router(session_router)
# 注册会话知识库路由（上传、列表、删除、清空；检索由任务链里的工具完成）
api_v1_router.include_router(kb_router)
# 注册服务间内部路由（共享密钥鉴权，不对外暴露）
api_v1_router.include_router(internal_router)
