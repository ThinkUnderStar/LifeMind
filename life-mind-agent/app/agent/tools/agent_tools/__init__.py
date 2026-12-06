"""
agent 自身的内置工具包（不属于任何插件，所有用户都可用）。

## 布局

- memory：用户级长期记忆的写入、检索与删除，命名空间常量也在这里
  （节点侧要与写入侧同源，改一处就够）；
- tasks：任务清单的增改，执行中调整计划用；
- knowledge：本会话知识库（用户上传的文档）检索；
- web：联网搜索，受运行时开关限制。

工具对象由上层 `app.agent.tools` 统一转出，包外不要直接写内部模块路径。
"""
from .knowledge import search_knowledge_base
from .memory import (
    USER_MEMORY_ITEM_MAX_CHARS,
    USER_MEMORY_MAX_ITEMS,
    USER_MEMORY_NAMESPACE,
    USER_MEMORY_TIME_FORMAT,
    delete_user_memory,
    describe_user_memory_delete,
    recall_memory,
    save_user_memory,
)
from .tasks import update_tasks
from .web import web_search


