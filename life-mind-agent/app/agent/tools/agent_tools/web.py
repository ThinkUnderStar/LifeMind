"""
联网搜索工具（Tavily）。

能否真正联网由运行时 config 里的 `enable_web_search` 决定，模型改不了这个开关：
它只能传 query，开关从 configurable 取，防止模型绕过限制。
"""
import logging

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.component_manager.tavily_component import TavilyManager
from app.util.any_to_str import format_tavily_response

logger = logging.getLogger(__name__)


@tool(name_or_callable="web_search")
async def web_search(query: str, config: RunnableConfig) -> str:
    """
    通过 Tavily 实时联网搜索，获取最新、准确的信息。

    什么时候该用：用户问的是时效性强、超出模型知识截止日期、需要外部事实核验的内容——
    最新新闻与事件、实时数据、近期发布的资料、或小众外部知识。模型靠自己记忆答不准时才调用。

    什么时候不该用：闲聊、常识、纯情绪表达；答案已经在本会话上下文或长期记忆里；
    用户明确说过不要联网的内容。

    搜索结果经过提炼，每条含标题、摘要和来源链接，并可能带 Tavily 生成的直接答案。
    能否使用由运行时开关决定：未开启时调用不会真正联网，只返回提示。

    :param query: 简洁、核心的搜索关键词或问题，不要写冗长的自然语言；
                  例如传 "LangGraph 1.6 新特性" 而不是 "你能告诉我 LangGraph 最近有哪些更新吗"
    """
    try:
        # 开关只在 config.configurable 里认：默认 0（关闭），必须显式给 1 才联网。
        # 模型只能传 query，改不了这个开关——它从运行时上下文取，防止模型绕过限制。
        enable = config.get("configurable", {}).get("enable_web_search", 0)
        if enable != 1:
            return "用户未开启联网搜索功能。"

        client = TavilyManager.get_client()
        response = await client.search(
            query=query,
            search_depth="advanced",
            max_results=5,
            include_answer=True,
            topic="general",
        )
        return format_tavily_response(response)
    except ImportError:
        logger.error("联网搜索失败：未安装 tavily-python 依赖")
        return "联网搜索暂不可用：服务端缺少依赖。"
    except ValueError:
        # TAVILY_API_KEY 未配置（Nacos 还没注入 / 漏配）
        logger.error("联网搜索失败：TAVILY_API_KEY 未配置")
        return "联网搜索暂不可用：未配置密钥。"
    except Exception:
        logger.error("联网搜索失败：query_len=%s", len(query), exc_info=True)
        return "联网搜索出错了，暂时取不到结果。"
