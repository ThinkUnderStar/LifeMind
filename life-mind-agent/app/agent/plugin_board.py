"""
插件板块：把「这位用户启用了哪些插件、各自能办什么」渲染成系统提示词里的一段。

## 三个数据来源，缺一不可

1. **用户启用了哪些** —— 网关注入的 `LifeMind-User-Plugins`（`configurable.enabled_plugins`）；
2. **每个插件能办什么** —— 账户库 `plugin_prompt` 表，经内部接口取，60s 缓存；
3. **这个插件在代码里到底有没有工具** —— `service_catalog.PLUGIN_TOOLS`。

第 3 条是这个模块存在的真正理由。文案与实现分别放在两个服务里，一旦出现
「说明书先写、工具后补」（health 现在就是这个状态）或「工具删了、说明书没删」，
模型就会照着文案承诺自己做不到的事，用户一问就穿帮，而且这种错**不报任何错**。

所以在渲染前做一次「有工具才写」的交叉校验：宁可少写一条，也不要写一条做不到的。

## 空值语义

用户一个插件都没启用 → 返回空串，模板里那一段变成空白；
提示词的用法说明已经写明「这一段为空就当作没有」，不需要在这里编一句解释。

## 失败策略

取不到说明书不是致命错误（对话本身还能进行），所以：
- 有旧缓存就用旧的（宁可写一份可能过时的能力，也不要让模型以为自己什么都不会）；
- 连旧缓存都没有就返回空串，并打一条 warning 供排查。
"""
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from app.agent.service_catalog import PLUGIN_TOOLS, parse_plugins
from app.client.account_client import account_service
from app.client.base import ServiceError

logger = logging.getLogger(__name__)

# 清单变动频率极低（改文案才会动），缓存 60 秒足够；
# 不用更长的 TTL：改完库里的文案，最多等一分钟生效，比要求重启进程合理。
_CACHE_TTL_SECONDS = 60.0

# (取到的时间戳, 清单)。进程内单份：清单是全局的，与用户无关
_cache: Optional[Tuple[float, List[Dict[str, Any]]]] = None


async def _load_prompts() -> List[Dict[str, Any]]:
    """
    取插件能力清单，带缓存与降级。

    :return: 清单（可能为空列表）
    """
    global _cache

    now = time.monotonic()
    if _cache is not None and now - _cache[0] < _CACHE_TTL_SECONDS:
        return _cache[1]

    try:
        prompts = await account_service.fetch_plugin_prompts()
    except ServiceError as e:
        # 取不到就沿用旧缓存；一份过时的能力描述比「什么都不写」对用户更有用
        if _cache is not None:
            logger.warning("插件能力清单拉取失败，沿用 %d 秒前的缓存：%s", int(now - _cache[0]), e)
            return _cache[1]
        logger.warning("插件能力清单拉取失败，本轮提示词不带插件板块：%s", e)
        return []

    _cache = (now, prompts)
    return prompts


def _format_capabilities(raw: str) -> str:
    """
    把「一行一条、以 - 开头」的能力原文渲染成缩进的列表项。

    原文已经是可读的清单，这里只做排版：去掉行首的 `- `，改成 `· ` 并缩进两格，
    让它挂在上面的插件名下，而不是和插件名同级。
    """
    lines: List[str] = []
    for line in (raw or "").splitlines():
        text = line.strip()
        if not text:
            continue
        if text.startswith(("- ", "* ")):
            text = text[2:].strip()
        lines.append(f"  · {text}")
    return "\n".join(lines)


async def render_plugin_board(enabled_plugins: Any) -> str:
    """
    渲染插件板块正文（不含小节标题与用法说明，那些在 prompts.py 里）。

    :param enabled_plugins: 插件集合或原始逗号串，来自 configurable.enabled_plugins
    :return: 形如「- 日程与待办：…\\n  · …」的多行文本；没有可用插件时为空串
    """
    plugins = (
        parse_plugins(enabled_plugins)
        if isinstance(enabled_plugins, str) or enabled_plugins is None
        else frozenset(enabled_plugins)
    )
    if not plugins:
        return ""

    prompts = await _load_prompts()
    if not prompts:
        return ""

    blocks: List[str] = []
    described: set[str] = set()

    for row in prompts:
        key = str(row.get("pluginKey") or "").strip()
        if not key or key not in plugins:
            continue
        # 交叉校验：代码里没有这个插件的工具，就不许在提示词里承诺
        if key not in PLUGIN_TOOLS:
            continue

        described.add(key)
        name = str(row.get("name") or key).strip()
        summary = str(row.get("summary") or "").strip()
        head = f"- {name}：{summary}" if summary else f"- {name}"
        body = _format_capabilities(str(row.get("capabilities") or ""))
        blocks.append(f"{head}\n{body}" if body else head)

    # 启用了、有工具、却没写说明书：不写进提示词（避免空口承诺），但留痕方便补数据
    missing = sorted(key for key in plugins if key in PLUGIN_TOOLS and key not in described)
    if missing:
        logger.warning(
            "这些插件已启用且有工具，但 plugin_prompt 里没有说明书，本轮提示词不会提到：%s", missing
        )

    return "\n".join(blocks)
