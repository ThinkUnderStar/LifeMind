from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    应用全局配置管理类。

    继承自 Pydantic 的 BaseSettings，具备自动从环境变量和 .env 文件中
    读取配置并覆盖默认值的能力，同时自带严格的类型校验。
    """
    # =================== server 相关配置参数 ======================
    APP_NAME: str = "life-mind-agent"
    SERVER_PORT: int = 8004
    SERVER_PATH: str = "/life-mind/agent"

    # =================== nacos 服务配置参数 =======================
    NACOS_SERVER: str = "127.0.0.1:8848"
    NACOS_NAMESPACE: str = ""
    NACOS_GROUP: str = "DEFAULT_GROUP"

    # =================== mysql 数据库配置参数 ======================
    MYSQL_URL: str = ""

    # ================== postgresql 相关配置 ======================
    POSTGRES_URL: str = ""

    # =============== milvus 向量数据库相关配置 =====================
    MILVUS_URI: str = ""
    MILVUS_TOKEN: str = ""
    MILVUS_DB_NAME: str = ""
    MILVUS_DIMENSION: int = 2560

    # ==================== redis 相关配置 =======================
    # 只用于存「中断信号」这类可丢的短期状态，不是必需依赖：
    # 连不上时相关功能静默降级，不影响对话主流程。
    REDIS_HOST: str = "127.0.0.1"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str = ""
    REDIS_DB: int = 0
    REDIS_MAX_CONNECTIONS: int = 20
    # 协议版本固定 RESP2：本机 Redis 不支持 HELLO(RESP3)，redis-py 会自动回落
    # 并打警告；回落发生在建连后，模块类命令的响应解析器不会跟着换，显式指定更稳。
    REDIS_PROTOCOL: int = 2
    # 单次命令超时（秒）：节点入口每轮要查好几次，无超时会把节点拖死
    REDIS_SOCKET_TIMEOUT: float = 1.0
    # 连接失败后的冷却时间（秒）：窗口内不再重试，避免每个请求都吃一次连接超时
    REDIS_RETRY_COOLDOWN: float = 10.0
    # 中断信号 key 前缀：一个会话一个 key，必须带 TTL，否则点过一次停止会永久生效
    REDIS_STOP_KEY_PREFIX: str = "lm:agent:stop:"
    REDIS_STOP_TTL: int = 600

    # =================== 记忆相关配置 ==========================
    # 会话记忆集合名前缀（不再是完整集合名）：一会话一集合，完整名为
    # {前缀}_{user_id}_{conversation_id}，由 nodes.py 的 _session_collection_name 生成。
    # 保留原配置项名是为了兼容 Nacos 上已有的 key，值也不变。
    SESSION_MEMORY_COLLECTION: str = "life_mind_session_memory"

    # =================== agent 相关配置 ==========================
    # 与用户交互的模型配置
    CHAT_MODEL_NAME: str = "chat-model"
    CHAT_MODEL_TEMPERATURE: float = 1.0
    CHAT_MODEL_BASE_URL: str = ""
    CHAT_MODEL_API_KEY: str = ""
    # 回答类型分类模型
    GATE_MODEL_NAME: str = ""
    # 任务计划模型
    PLANNER_MODEL_NAME: str = ""
    # provider=ollama 走本地；provider=openai 走官网（复用 CHAT_MODEL_BASE_URL/API_KEY）
    PLANNER_MODEL_PROVIDER: str = "ollama"

    # =================== RAG 相关配置 =====================
    # 文本切分相关配置
    SPLIT_CHUNK_SIZE: int = 512
    SPLIT_CHUNK_OVERLAP: int = 64
    # 检索相关配置
    # 单查询召回的候选条数：要比最终送 LLM 的条数大得多，否则阈值一筛就没东西可精排
    RETRIEVE_TOP_K: int = 40
    # 原始余弦相似度下限：低于它的候选直接丢弃，不参与精排
    # 值域是 [-1, 1]，中文 embedding 常见分档：无关 ≤0.35、相关 0.5+
    RETRIEVE_SCORE_THRESHOLD: float = 0.4
    # 最终送进大模型的条数：再多只涨 token 成本，对答案质量的边际收益很低
    RETRIEVE_FINAL_TOP_K: int = 6
    # 阈值把候选全清空时是否兜底：开启后「问了就一定有东西可答」，
    # 代价是与知识库无关的问题也会拿到几条最相近的切片，模型可能硬答
    RETRIEVE_FALLBACK_ON_EMPTY: bool = False
    # 兜底取几条：不再应用阈值，纯按相似度取最相近的若干块
    RETRIEVE_FALLBACK_TOP_K: int = 10
    # 嵌入模型相关配置
    EMBEDDING_MODEL: str = ""
    EMBEDDING_CACHE_PATH: str = ""
    # 精排相关配置
    RERANKER_MODEL: str = ""
    RERANKER_TOP_N: int = 10
    # 查询变体相关配置
    MULTI_QUERY_MODEL: str = ""

    # =================== 会话知识库配置 =====================
    # 上传文件落盘根目录：按 {root}/{user_id}/{uuid}.{ext} 存，文件是资料不是记忆，
    # 不写 MinIO——知识库只在单机 agent 里被检索，落本地磁盘少一层依赖。
    KB_DOCUMENT_ROOT: str = "./kb_documents"
    # 单个文件上限（MB）。超过这个量级，解析 + 嵌入会把一次上传拖到分钟级，
    # 而前端等待是有上限的；真要传大文件应当走异步任务，当前先卡住上限。
    KB_MAX_FILE_MB: int = 30
    # 单会话最多保留几个文件：每个文件都要走一遍解析与嵌入，没有上限时
    # 用户可以堆到几百个，每次检索的精排候选和维护成本都会失控。
    KB_MAX_DOCUMENTS: int = 50
    # 是否合并同章节的相邻块。关掉后送给模型的是零散块（更省 token、丢上下文），
    # 与 Aura 默认开启保持一致；实测无效时可以只改 Nacos 配置，不用动代码。
    KB_NEIGHBOR_MERGE: bool = True

    # =================== 联网搜索相关配置 =====================
    # Tavily API Key：具体值由 Nacos agent.yaml 注入
    TAVILY_API_KEY: str = ""

    # =================== 组件服务地址 ==========================
    # 日程服务的直连地址（含 context-path）。
    #
    # 为什么直连而不经网关：网关的 JWT 过滤器会用 token 里的声明覆盖
    # LifeMind-User-Id，而 agent 手上没有用户 token，走网关反而注入不进正确身份；
    # 下游服务本就是内网部署、只信任注入头，所以 service-to-service 直接打端口。
    # 换机器或上容器时改 Nacos 上的 schedule_service_url 即可，不用改代码。
    SCHEDULE_SERVICE_URL: str = "http://127.0.0.1:8005/life-mind/schedule"

    # 账户服务地址（含 context-path）。只用于读插件能力描述（/user/internal/plugin-prompts），
    # 那是内网 permitAll 的清单接口，与该请求的用户身份无关，所以调用时不带身份头。
    ACCOUNT_SERVICE_URL: str = "http://127.0.0.1:8002/life-mind/account"

    # 健康服务地址（含 context-path）。
    # 只用于 /internal/** 这几个接口：它们不吃网关身份头，改成用共享密钥
    # X-Internal-Token 鉴权，userId 由请求体显式给出（见 InternalController 的类注释）。
    HEALTH_SERVICE_URL: str = "http://127.0.0.1:8006/life-mind/health"

    # 账单服务地址（含 context-path）。直连不经网关，原因同日程服务。
    # 默认值可用；要改地址在 Nacos agent.yaml 配 bill_service_url 覆盖即可。
    BILL_SERVICE_URL: str = "http://127.0.0.1:8007/life-mind/bill"

    # 内部接口共享密钥（健康服务定时任务调 agent 用）。
    # 留空 = 不启用任何内部接口：deps.require_internal_token 会一律拒绝，
    # 防止有人绕过网关直接打 8004 的 /v1/internal/**。上线必须在 Nacos 配非空值。
    INTERNAL_API_TOKEN: str = ""

    # ==================== Pydantic 配置加载规则 ====================
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore"
    )

#创建全局配置类对象
settings = Settings()
