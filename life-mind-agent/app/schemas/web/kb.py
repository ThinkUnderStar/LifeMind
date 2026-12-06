"""知识库接口的出参结构。

放在单独文件而不是塞进 response.py：那个文件是「会话/消息/任务」的公共契约，
知识库只有本模块在用，混进去会让它继续变胖，也容易和 Java 侧 DTO 混淆。
"""
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class KbInfoDto(BaseModel):
    """知识库本身。一个会话最多一条。"""

    id: int = Field(description="知识库ID；Milvus 集合名由它派生")
    conversation_id: int = Field(description="归属会话ID")
    title: str = Field(description="知识库名称，默认取会话标题")
    document_count: int = Field(default=0, description="已成功入库的文件数")
    enabled: bool = Field(default=True, description="是否关联到本会话：false 时文件保留但不进提示词、不参与检索")
    collection_name: str = Field(description="向量集合名，仅用于排障展示")
    create_time: Optional[datetime] = Field(default=None, description="创建时间")


class KbDocumentDto(BaseModel):
    """一个知识库文件。

    status 三档：0-处理中 1-可用 2-失败。失败时 error_msg 是要直接展示给用户的
    原因（例如「该 PDF 没有文本层且 OCR 组件不可用」），不要在前端再翻译一遍。
    """

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description="文件ID")
    kb_id: int = Field(description="所属知识库ID")
    file_name: str = Field(description="原始文件名")
    file_size: int = Field(default=0, description="文件字节数")
    file_ext: str = Field(default="", description="扩展名：pdf/docx/txt/md")
    chunk_count: int = Field(default=0, description="入库块数")
    status: int = Field(default=1, description="0-处理中 1-可用 2-失败")
    error_msg: Optional[str] = Field(default=None, description="失败原因")
    create_time: Optional[datetime] = Field(default=None, description="上传时间")


class KbOverviewDto(BaseModel):
    """知识库面板的一次查询结果。

    库还没建时 kb=None、documents 为空——「还没传过文件」是正常状态。
    """

    kb: Optional[KbInfoDto] = Field(default=None, description="知识库；还没上传过文件时为 None")
    documents: List[KbDocumentDto] = Field(default_factory=list, description="文件列表，新传的在前")
