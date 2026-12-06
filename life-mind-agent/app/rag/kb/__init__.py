"""会话知识库的 RAG 链路（与 `app.rag.memory` 的会话记忆链路互不影响）。

`app.rag.memory` 那套是「一会话一集合」的对话记忆，块结构简单（text + 消息元数据）；
这里是用户上传文档的知识库，多一层文档解析（docx/pdf/txt/md）、页码与章节溯源、
表格序列化和扫描件 OCR。两条链路共用嵌入、精排、多查询改写组件，但集合结构、
切块规则、结果格式都不同，所以分开放，改一条不会牵动另一条。

模块顺序即一条文档的生命周期：
document_processor（切块）→ embedding（向量化）→ vector_store（入库）→ rag_flow（检索）。
"""
