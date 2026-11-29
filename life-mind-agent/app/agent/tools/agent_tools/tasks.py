"""
任务清单工具：运行中新增任务，或改一条还没执行的任务目标。

任务行落在 MySQL 的 agent_task 表，同一个 task_bind_id 把任务绑到具体那条对话上。
ORM 实体只留在 db 会话里，进 State 的是纯数据对象 TaskItem。
"""
import logging
from typing import Annotated, List

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import InjectedToolArg, tool

from app.db.mysql.entities import AgentTaskEntity
from app.db.mysql.session import session_scope
from app.schemas.graph.state import State, TaskItem

logger = logging.getLogger(__name__)


@tool(name_or_callable="update_tasks")
async def update_tasks(
        state: Annotated[State, InjectedToolArg()],
        config: RunnableConfig,
        updated_tasks: List[TaskItem],
) -> List[TaskItem]:
    """
    新增任务，或按 id 改一条还没执行（pending）的任务目标。

    什么时候该用：执行中发现清单缺一步就新增；某条尚未运行的任务目标要改写，就传它的 id。
    正在执行（running）或已完成（done）的任务改不了——即便传了 id 也不会生效。

    :param updated_tasks: 要变更的任务列表；不带 id = 新增，带 id = 改那条的目标文本
    """
    configurable = config.get("configurable", {})
    conversation_id = configurable.get("conversation_id") or configurable.get("thread_id")
    tasks = state.task_list
    task_bind_id = state.task_bind_id
    async with session_scope() as db:
        for updated_task in updated_tasks:
            if not updated_task.id:
                new_task = AgentTaskEntity(
                    conversation_id=conversation_id,
                    task_bind_id=task_bind_id,
                    goal=updated_task.goal,
                    status="pending",
                )
                db.add(new_task)
                await db.commit()
                await db.refresh(new_task)

                # ORM 实体只留在 db 会话里；额外创建纯数据对象放进 State 的任务清单
                tasks.append(TaskItem(
                    id=new_task.id,
                    conversation_id=conversation_id,
                    task_bind_id=task_bind_id,
                    goal=updated_task.goal,
                    status="pending",
                ))

            else:
                # 有 id = 修改已有任务：只有还没执行（pending）的能改。
                # 状态以 State 任务清单里的真实值为准，不信模型传来的 updated_task.status；
                # 正在执行（running）或已完成（done）的一律跳过——不改库、也不改任务清单。
                old_task = next((t for t in tasks if t.id == updated_task.id), None)
                if old_task is None:
                    logger.warning("修改任务时任务清单里没有 id=%s 的任务，已跳过", updated_task.id)
                    continue
                if old_task.status != "pending":
                    logger.warning("任务 id=%s 状态为 %s（非 pending），不允许修改，已跳过",
                                   updated_task.id, old_task.status)
                    continue

                # 先查库里是否真有这一行，再改目标文本并提交；查不到就跳过，避免改出一个孤儿状态
                db_task = await db.get(AgentTaskEntity, updated_task.id)
                if db_task is None:
                    logger.error("数据库中没有 id=%s 的任务，已跳过修改", updated_task.id)
                    continue
                db_task.goal = updated_task.goal
                await db.commit()

                # 原地更新任务清单里那条：只重写目标文本，状态仍是 pending、id 与 result 不变
                old_task.goal = updated_task.goal

    # 返回最新任务清单：新增的已 append、修改的已原地更新，其余保持原样
    return tasks
