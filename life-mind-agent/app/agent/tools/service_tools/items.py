"""
日程插件：单条事项的工具（新建、修改、完成、取消、删除，以及查询与统计）。

工具名统一「schedule_动作」；只读的那几个登记在包级 `READONLY_TOOL_NAMES` 里免确认，
其余默认敏感，执行前由 approval_gate 触发人工确认。批量操作见 batch.py。
"""
import logging
from typing import Annotated, Any, Dict, List, Literal, Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from pydantic import Field

from app.client.base import ServiceError
from app.client.schedule_client import schedule_service

from .common import (
    MAX_PAGE_SIZE,
    NO_IDENTITY,
    _build_item_body,
    _detail_after_write,
    _fmt_item,
    _fmt_page,
    _identity,
    resolve_item_dates,
    resolve_remind_offsets,
)

logger = logging.getLogger(__name__)


@tool(name_or_callable="schedule_create_item")
async def schedule_create_item(
        config: RunnableConfig,
        item_type: Literal["schedule", "todo"],
        title: str,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        due_time: Optional[str] = None,
        location: Optional[str] = None,
        content: Optional[str] = None,
        priority: Optional[int] = None,
        remind_offsets: Annotated[List[int], Field(
            description="提前多少分钟提醒，到点系统会推给用户。用户说「提前半小时」传 [30]、"
                        "「提前一小时」传 [60]、「提前一天」传 [1440]、「准时」传 [0]。"
                        "用户明确提了提醒时间就必须传，不传等于没设提醒；没提就传空数组。"
        )] = [],
        request_id: Optional[str] = None,
) -> str:
    """
    新建一条日程或待办。

    本工具支持提醒：提前量填进 remind_offsets，到点系统会推给用户，
    不需要让用户去手机日历里自己设，也不要对用户说「提醒没法自动弹出」。
    用户说了「提前半小时提醒」「提前一天」而参数里没传 remind_offsets，
    等于这条提醒根本没建，用户到点收不到——这算任务没做完。

    什么时候该用：用户说「记一下明天下午三点和产品开会」「提醒我周五交周报」
    「下周一上午体检」——凡是要落在具体时间点上、以后还要回看的事。

    两种类型怎么选：
    - schedule（日程）：有明确的开始时间，占一个时间段，比如会议、体检、出行；
    - todo（待办）：只有截止时间或干脆没有时间，做完打勾即可，比如「买牛奶」。

    什么时候不该用：随手记的一段文字、没有时间也不打算打勾的内容，用备忘录工具。

    时间怎么写：必须是绝对时间，格式「2026-11-21 15:00:00」或「2026-11-21」；
    用户说「明天下午三点」，你要先按当前日期换算成具体日期再传，不要传相对说法。
    日程必须给 start_time；待办建议给 due_time——没有截止时间的待办算不出提醒时刻，
    提醒会被跳过。
    结束时间：用户没说时，日程按开始时间 + 1 小时补 end_time，不要留空。

    提醒怎么传：用户说了「提前半小时提醒」「提前一天」「准时提醒」这类要求时，
    必须换算成分钟填进 remind_offsets（半小时=30、一小时=60、一天=1440、准时=0）。
    用户没提提醒，这项就不传，不要自己替他加默认值。

    :param config: 运行时上下文，由框架注入
    :param item_type: schedule-日程 todo-待办
    :param title: 标题，一句话说清是什么事
    :param start_time: 开始时间，日程必填
    :param end_time: 结束时间，可空
    :param due_time: 截止时间，待办使用
    :param location: 地点，仅日程
    :param content: 备注、详细内容
    :param priority: 优先级 0-低 1-中 2-高，默认中
    :param remind_offsets: 提前多少分钟提醒，如 [30] 表示提前半小时、[0] 表示准时；
                           最多 10 个，最远提前 7 天
    :param request_id: 幂等键，可选。同一次重试传同一个值只会建一条；
                       注意删除后用同一个键重建会被拒（服务端唯一索引仍占着），
                       所以只在明确重放上一次请求时传
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    # 模型经常在这个参数上出错：要么不填（回复里答应了「14:30 提醒你」，库里一条提醒都没有），
    # 要么填个错的（用户说提前半小时，它填 0 表示准时）。提示词层面绕了七版都没用，
    # 所以以用户原话为准重算一次；只有原话里压根没提提前量时才用模型给的值。
    remind_offsets = resolve_remind_offsets(config, remind_offsets)

    # 日期同理：8B 算不了「明天=今天+1」，今天 11-29 说「明天」它落库 11-29。
    # 只校正日期段，时刻保留模型给的（它判断「下午三点」通常是对的）。
    start_time, end_time, due_time = resolve_item_dates(config, start_time, end_time, due_time)

    body = _build_item_body(
        item_type=item_type, title=title, content=content, location=location,
        start_time=start_time, end_time=end_time, due_time=due_time,
        priority=priority, remind_offsets=remind_offsets,
    )
    if request_id:
        body["requestId"] = request_id

    try:
        item = await schedule_service.create_item(identity, body)
    except ServiceError as e:
        return f"创建失败：{e.message}"

    logger.info("agent 创建事项成功：user_id=%s item_id=%s", identity.user_id, (item or {}).get("id"))

    # 创建接口的返回体不带 remindOffsets，模型看回来以为「没设提醒」，
    # 于是回复用户「未设提醒」——实际库里已经落了。回查一次详情把提醒带回去。
    item_id = (item or {}).get("id")
    if item_id:
        return f"已创建，{await _detail_after_write(identity, item_id)}"
    return f"已创建，{_fmt_item(item)}"



@tool(name_or_callable="schedule_update_item")
async def schedule_update_item(
        config: RunnableConfig,
        item_id: int,
        title: Optional[str] = None,
        content: Optional[str] = None,
        location: Optional[str] = None,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        due_time: Optional[str] = None,
        priority: Optional[int] = None,
        remind_offsets: Optional[List[int]] = None,
        clear_fields: Optional[List[str]] = None,
) -> str:
    """
    修改一条已有事项，只传要改的字段。

    什么时候该用：用户说「把那个会改到四点」「地点改成三号会议室」「这个不急，降到低优先级」。
    改时间后提醒会自动按原提前量重算，不需要另外调工具。

    什么时候不该用：只是改状态（完成 / 取消）——那两个有专门工具，语义不同，
    混用会让「已完成」和「已取消」在用户眼里失去区别。

    字段留空表示不改，不是清空。要清空某个字段，把字段名放进 clear_fields。
    这两件事必须分开传：只传空值的话，和「这次不改」无法区分。

    :param config: 运行时上下文，由框架注入
    :param item_id: 要改的事项ID
    :param title: 新标题
    :param content: 新备注内容
    :param location: 新地点
    :param start_time: 新开始时间，格式「2026-11-21 15:00:00」
    :param end_time: 新结束时间
    :param due_time: 新截止时间
    :param priority: 新优先级 0-低 1-中 2-高
    :param remind_offsets: 新的提醒偏移；空列表 [] 表示取消全部提醒；
                           不传表示保留原提醒不变
    :param clear_fields: 要清空的字段名，可选值 content / location / endTime / dueTime / tags，
                         例如 ["location"] 表示把地点去掉
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    body = _build_item_body(
        title=title, content=content, location=location,
        start_time=start_time, end_time=end_time, due_time=due_time,
        priority=priority, remind_offsets=remind_offsets,
    )
    body["id"] = item_id
    if clear_fields:
        body["clearFields"] = clear_fields

    if len(body) == 1:
        return "没有要修改的内容，这次调用被忽略了。"

    try:
        item = await schedule_service.update_item(identity, body)
    except ServiceError as e:
        return f"修改失败：{e.message}"

    logger.info("agent 修改事项成功：user_id=%s item_id=%s", identity.user_id, item_id)
    return f"已修改，{_fmt_item(item)}"



@tool(name_or_callable="schedule_complete_item")
async def schedule_complete_item(
        config: RunnableConfig,
        item_id: int,
        completed: bool = True,
) -> str:
    """
    把一条待办 / 日程标记为已完成，或撤销完成。

    什么时候该用：用户说「买牛奶那件事做完了」「刚才那个会开完了」。
    标记完成后该事项尚未发出的提醒会被自动取消——事情都做完了不该再弹提醒。

    撤销完成传 completed=false，用于「我刚才勾错了」。

    :param config: 运行时上下文，由框架注入
    :param item_id: 事项ID
    :param completed: true-标记完成（默认） false-撤销完成
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    try:
        await schedule_service.complete_item(identity, item_id, completed)
    except ServiceError as e:
        return f"操作失败：{e.message}"

    # 完成接口返回的是 Result<Void>（data 为 null），回查一次拿真实状态再告诉模型。
    # 不回查就只能说「已标记完成」，模型无法确认改没改成功，也没法向用户复述当前状态
    action = "已标记完成" if completed else "已撤销完成"
    logger.info("agent 变更完成状态：user_id=%s item_id=%s completed=%s", identity.user_id, item_id, completed)
    return f"{action}，{await _detail_after_write(identity, item_id)}"



@tool(name_or_callable="schedule_cancel_item")
async def schedule_cancel_item(config: RunnableConfig, item_id: int) -> str:
    """
    取消一条事项（不做了，但保留记录）。

    什么时候该用：用户说「那个会取消了」「这趟行程不去了」——事情不会发生，
    但以后要能查到它曾经存在过。

    与删除的区别很重要：取消后仍能在「已取消」里翻到，也能一键恢复；
    删除是逻辑删除，列表和统计里彻底看不见。
    用户只是不做了，用这个；用户说「删掉，别让我再看到」，用删除工具。

    :param config: 运行时上下文，由框架注入
    :param item_id: 事项ID
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    try:
        await schedule_service.cancel_item(identity, item_id)
    except ServiceError as e:
        return f"取消失败：{e.message}"

    logger.info("agent 取消事项：user_id=%s item_id=%s", identity.user_id, item_id)
    return f"已取消，{await _detail_after_write(identity, item_id)}"



@tool(name_or_callable="schedule_delete_item")
async def schedule_delete_item(config: RunnableConfig, item_id: int) -> str:
    """
    删除一条事项（不可在列表里恢复）。

    什么时候该用：用户明确说「删掉」「别让我再看到这条」，
    或者发现是重复建的、建错了需要清掉。

    只是不做了（比如会议取消）不要用这个，用取消——删掉会让这段历史凭空消失。

    :param config: 运行时上下文，由框架注入
    :param item_id: 事项ID
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    try:
        await schedule_service.delete_item(identity, item_id)
    except ServiceError as e:
        return f"删除失败：{e.message}"

    logger.info("agent 删除事项：user_id=%s item_id=%s", identity.user_id, item_id)
    return f"已删除事项 id={item_id}。"



@tool(name_or_callable="schedule_get_item")
async def schedule_get_item(config: RunnableConfig, item_id: int) -> str:
    """
    查一条事项的完整信息（含还没发出的提醒）。

    什么时候该用：你已经知道 id，要确认细节——「那个会具体几点」「我之前设的提醒是提前多久」；
    或者刚做完写操作，想核对结果。

    不知道 id 时不要用这个，先用列表工具按条件找。

    :param config: 运行时上下文，由框架注入
    :param item_id: 事项ID
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    try:
        item = await schedule_service.get_item(identity, item_id)
    except ServiceError as e:
        return f"查询失败：{e.message}"

    return _fmt_item(item)



@tool(name_or_callable="schedule_list_items")
async def schedule_list_items(
        config: RunnableConfig,
        item_type: Optional[Literal["schedule", "todo"]] = None,
        status: Optional[int] = None,
        keyword: Optional[str] = None,
        date: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        overdue: Optional[bool] = None,
        page_num: Optional[int] = None,
        page_size: Optional[int] = None,
) -> str:
    """
    分页查询事项。用户问「我今天有什么事」「这周有什么安排」「还有哪些没做完」时用这个。

    几种典型问法怎么传参：
    - 「今天有什么」→ date="2026-11-21"
    - 「这周安排」→ start_date="2026-11-17", end_date="2026-11-23"
    - 「还没做完的」→ status=0
    - 「逾期了哪些」→ overdue=true
    - 「关于开会的」→ keyword="会"

    date 与 start_date/end_date 是两种口径，不要同时用。
    overdue=true 时 item_type 和 status 会被忽略——「逾期」本身已经限定了
    「待办 + 未完成」。

    :param config: 运行时上下文，由框架注入
    :param item_type: schedule-只要日程 todo-只要待办，不传查全部
    :param status: 0-未完成 1-已完成 2-已取消，不传查全部
    :param keyword: 标题/内容关键词
    :param date: 只看某一天，格式 2026-11-21
    :param start_date: 区间起点（含），格式 2026-11-17
    :param end_date: 区间终点（含），格式 2026-11-23
    :param overdue: true 时只返回逾期未完成的待办
    :param page_num: 页码，从 1 开始
    :param page_size: 每页条数，默认 20，上限 50
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    params = {
        "itemType": item_type,
        "status": status,
        "keyword": keyword,
        "date": date,
        "startDate": start_date,
        "endDate": end_date,
        "overdue": overdue,
        "pageNum": page_num or 1,
        "pageSize": min(page_size or 20, MAX_PAGE_SIZE),
    }

    try:
        page = await schedule_service.list_items(identity, params)
    except ServiceError as e:
        return f"查询失败：{e.message}"

    return _fmt_page(page)



@tool(name_or_callable="schedule_overview")
async def schedule_overview(config: RunnableConfig) -> str:
    """
    看板数字：今天几个日程、今天几个待办、完成几个、逾期几个、本周完成率。

    什么时候该用：用户问「我今天忙不忙」「最近效率怎么样」这类**概况**问题。
    要具体条目（「是哪几件事」）时用列表工具，这里只有数字。

    :param config: 运行时上下文，由框架注入
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    try:
        data = await schedule_service.overview(identity) or {}
    except ServiceError as e:
        return f"查询失败：{e.message}"

    return (
        f"今日日程 {data.get('todayScheduleCount', 0)} 个；"
        f"今日待办 {data.get('todayTodoCount', 0)} 个（已完成 {data.get('todayTodoDoneCount', 0)}）；"
        f"逾期未完成 {data.get('overdueTodoCount', 0)} 个；"
        f"本周待办 {data.get('weekTodoCount', 0)} 个（完成 {data.get('weekTodoDoneCount', 0)}，"
        f"完成率 {data.get('weekCompletionRate', 0)}%）。"
    )



@tool(name_or_callable="schedule_daily_stats")
async def schedule_daily_stats(
        config: RunnableConfig,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
) -> str:
    """
    按天统计的事项数量，用来画柱状图或回答「这周哪天最忙」。

    只返回有数据的日子，没有事项的日期不会补 0——需要连续日期轴时你自己按区间补。

    什么时候该用：用户要求看趋势、图表数据，或者问「最近哪天事最多」。
    「今天有几件事」这种单点问题用概览工具更直接。

    :param config: 运行时上下文，由框架注入
    :param start_date: 起始日期，格式 2026-11-17；不传由服务端决定
    :param end_date: 结束日期，格式 2026-11-23
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    try:
        rows = await schedule_service.daily_stats(identity, start_date, end_date) or []
    except ServiceError as e:
        return f"查询失败：{e.message}"

    if not rows:
        return "这段时间没有任何事项。"

    lines = [f"{len(rows)} 天有事项："]
    lines.extend(
        f"- {row.get('date')}：日程 {row.get('scheduleCount', 0)} 个，"
        f"待办 {row.get('todoCount', 0)} 个（完成 {row.get('todoDoneCount', 0)}）"
        for row in rows
    )
    return "\n".join(lines)



@tool(name_or_callable="schedule_upcoming_reminders")
async def schedule_upcoming_reminders(config: RunnableConfig, days: int = 3) -> str:
    """
    未来几天内即将触发的提醒。

    什么时候该用：用户问「接下来几天会提醒我什么」「我设了哪些提醒」，
    或者你要确认某个提醒到底有没有设上。

    :param config: 运行时上下文，由框架注入
    :param days: 往后看几天，默认 3
    """
    identity = _identity(config)
    if identity is None:
        return NO_IDENTITY

    try:
        rows = await schedule_service.upcoming_reminders(identity, days) or []
    except ServiceError as e:
        return f"查询失败：{e.message}"

    if not rows:
        return f"未来 {days} 天内没有将要触发的提醒。"

    lines = [f"未来 {days} 天有 {len(rows)} 条提醒："]
    for row in rows:
        offset = row.get("offsetMinutes")
        offset_text = "准时" if offset == 0 else f"提前{offset}分钟"
        lines.append(f"- {row.get('remindTime')} 提醒「{row.get('title')}」（{offset_text}）")
    return "\n".join(lines)
