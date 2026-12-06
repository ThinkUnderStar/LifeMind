# LifeMind

中文 | **[English](README.en.md)**

把日程、待办、备忘、账单、健康记录收进一个对话窗口：说一句话就记下，需要时直接问它。

不是「又一个 ChatGPT 套壳」——对话只是入口，真正的数据在 MySQL 里、在五个业务服务里，模型只负责把自然语言翻成一次工具调用，写入前还要你确认。

## 能做什么

| 能力 | 说明 |
|---|---|
| 日程与待办 | 「明天下午三点项目评审，提前半小时提醒我」→ 建日程 + 建提醒；支持重复日程、改期、删单次或整条 |
| 备忘 | 一句话记下，按关键词翻 |
| 账单 | 记一笔、按月统计、订阅扣费提醒、余额预警 |
| 健康 | 体重/睡眠/运动记录、情绪日记、按周看趋势 |
| 会话知识库 | 上传 PDF / Word / 纯文本，在对话里按内容提问；一个会话一个库 |
| 联网搜索 | 需要外部信息时按需触发，不是每轮都搜 |

纯对话模式下不绑任何工具，聊什么答什么；工作模式下才走「判断 → 规划 → 执行 → 确认」。

## 架构

```
浏览器 ──► nginx :8088
             ├── /       → dist 静态文件（构建产物，nginx 直接读）
             ├── /minio  → MinIO :9000（头像、反馈截图）
             └── /api    → gateway :8001
                             ├─ 校验 JWT，注入 LifeMind-User-Id / -Roles / -Scopes
                             └─ lb:// ──┬─► account  :8002
                                        ├─► message  :8003
                                        ├─► schedule :8005
                                        ├─► health   :8006
                                        ├─► bill     :8007
                                        └─► agent    :8004

agent :8004 ──┬─► MySQL（会话、消息、知识库元数据）
              ├─► PostgreSQL（LangGraph checkpoint）
              ├─► Milvus（向量）
              ├─► Redis（中断信号）
              ├─► Ollama / DeepSeek（模型）
              └─► 直连 schedule / account / health / bill（透传身份头，不经网关）
```

| 模块 | 端口 | 技术栈 | 职责 |
|---|---|---|---|
| `life-mind-gateway` | 8001 | Spring Cloud Gateway | 唯一入口。校验 JWT，把 `LifeMind-User-Id` / `-User-Roles` / `-User-Scopes` 注入下游 |
| `life-mind-account` | 8002 | Spring Boot 3 + MyBatis-Plus | 账号、登录、插件开关、插件提示词 |
| `life-mind-message` | 8003 | Spring Boot 3 + RocketMQ | 通知、到点提醒投递、意见反馈 |
| `life-mind-agent` | 8004 | FastAPI + LangGraph | 对话编排、工具调用、RAG、会话记忆 |
| `life-mind-schedule` | 8005 | Spring Boot 3 + RocketMQ | 日程、待办、重复规则、提醒 |
| `life-mind-health` | 8006 | Spring Boot 3 | 健康记录、情绪日记 |
| `life-mind-bill` | 8007 | Spring Boot 3 | 账单、订阅、余额预警 |
| `life-mind-web` | 8088 | Vue 3 + Vite（仅构建） | 对话 + 工作区面板，产物由 nginx 托管 |

中间件：Nacos、MySQL 8、Redis、Milvus、PostgreSQL、RocketMQ、MinIO、Ollama。

## 目录

```
life-mind-gateway/    # 网关：路由、JWT、身份注入
life-mind-account/    # 账号与插件配置
life-mind-message/    # 通知与提醒投递
life-mind-agent/      # Python：LangGraph 编排 + RAG
  app/agent/          #   图定义与节点
  app/rag/            #   memory（会话记忆）+ kb（会话知识库）
  app/service_tools/  #   按插件分包的工具实现
  sql/                #   建表脚本
life-mind-schedule/   # 日程与待办
life-mind-health/     # 健康
life-mind-bill/       # 账单
life-mind-web/        # 前端
```

## 环境要求

- JDK 21
- Maven 3.9+
- Python 3.12+（开发机为 3.14）
- Node 18+
- MySQL 8.0、Redis、Nacos 2.x、Milvus 2.x、PostgreSQL 14+、RocketMQ 4.9+、MinIO、Ollama

## 启动

### 1. 中间件

按默认端口起好即可：MySQL `3306`、Redis `6379`、PostgreSQL `5432`、Milvus `19530`、RocketMQ `9876`、MinIO `9000`、Ollama `11434`。

Nacos 本项目统一用 **18848**，Java 服务和 agent 都指向它（agent 的地址写在 `life-mind-agent/.env` 的 `NACOS_SERVER`）。

### 2. 建库

```sql
CREATE DATABASE life_mind_account  DEFAULT CHARSET utf8mb4;
CREATE DATABASE life_mind_agent    DEFAULT CHARSET utf8mb4;
CREATE DATABASE life_mind_message  DEFAULT CHARSET utf8mb4;
CREATE DATABASE life_mind_schedule DEFAULT CHARSET utf8mb4;
CREATE DATABASE life_mind_health   DEFAULT CHARSET utf8mb4;
CREATE DATABASE life_mind_bill     DEFAULT CHARSET utf8mb4;

-- agent 的会话记忆存在 PG，不是 MySQL
CREATE DATABASE life_mind_agent_memory;
```

再执行建表脚本：

- `life-mind-account/src/main/resources/db/` 下的 `create_*.sql`（用户、身份、权限、插件）
- `life-mind-account/sql/plugin_prompt.sql`（插件提示词种子数据）
- `life-mind-agent/sql/` 下的 `knowledge_base.sql`、`create_agent_task.sql` 等

> `schedule` / `health` / `bill` / `message` 四个服务的建表语句**目前没有版本化**，表结构以各自实体类的 `@TableName` 为准（共 12 张表）。换机器时需要按实体补 DDL，这是当前的缺口。

Milvus 需要先建库 `life_mind`（向量维度 `2560`，与嵌入模型 `qwen3-embedding:4b` 对齐）。

### 3. Nacos 配置

业务配置**不在仓库里**，全部从 Nacos 拉，分组 `LIFE_MIND_CONFIG`：

| dataId | 用途 |
|---|---|
| `redis.yaml` | Redis 连接 |
| `jwt_key.yaml` | JWT 签名密钥 |
| `gateway.yaml` | 路由表（全部 `lb://` 走服务发现）、CORS |
| `account.yaml` | 账号库、插件配置 |
| `message.yaml` | 消息库、RocketMQ |
| `schedule.yaml` | 日程库、RocketMQ |
| `health.yaml` | 健康库 |
| `bill.yaml` | 账单库、MQ、加密密钥 |

agent 另有一份 `agent.yaml`（分组见 `.env` 的 `NACOS_GROUP`），包含模型地址、数据库 URL、RAG 参数。可配置的字段全部列在 `life-mind-agent/app/core/settings.py` 里，每一项都有默认值和注释。

服务发现分组统一 `LIFE_MIND_GROUP`，所有服务以 `ephemeral: true` 注册。

### 4. 后端

```bash
# 六个 Java 服务，各自打包
mvn -f life-mind-account/pom.xml clean package -DskipTests
java -jar life-mind-account/target/life-mind-account-0.0.1-SNAPSHOT.jar
# 其余五个同理：gateway / message / schedule / health / bill
```

agent 不能直接 `uvicorn main:app`：

```bash
cd life-mind-agent
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt   # Windows
# .venv/bin/pip install -r requirements.txt     # macOS / Linux

# Windows 必须带这几个变量：注册地址、分组、离线模式
$env:NACOS_GROUP='LIFE_MIND_GROUP'
$env:NACOS_REGISTER_IP='127.0.0.1'
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'

.venv/Scripts/python run.py
```

> `run.py` 里把事件循环换成了 `SelectorEventLoop`。Windows 默认的 Proactor 会让 psycopg3 直接拒绝连接，报 `Psycopg cannot use the 'ProactorEventLoop'`，而且是在建 checkpoint saver 时就抛，lifespan 里补救已经来不及。

Java 服务注册到 Nacos 需要 30–60 秒。开发机上如果根目录有 `scripts/`（本机便利脚本，不入库），可以用 `scripts\启动后端.cmd` 一把拉起并看状态。

### 5. 前端

```bash
cd life-mind-web
npm install
npm run dev
```

`npm run dev` 走三步：`vite build` 出 `dist` → 把产物同步到 nginx 的静态根目录 → 起 nginx（8088）。**中间没有 Vite dev server**，浏览器拿到的就是最终部署的那份文件，所以不会出现「开发时好好的，一构建就白屏」。

代价是改完代码要重新构建：Ctrl+C 后重跑 `npm run dev`。只想重启 nginx 不动产物，用 `npm run serve`。

nginx 在这个项目里是**必需组件**，不是可选项——它既是静态服务器，也是唯一反代层（`/api` → 网关，`/minio` → MinIO）。找不到 nginx 会直接报错并列出三个可放的位置，不再降级。

浏览器开 **http://localhost:8088**。

> 项目路径含非 ASCII 字符时（本机是「桌面\勿动\LifeMind」），nginx 打不开文件——它内部走 ANSI 版 Win32 API。脚本会自动把 exe 和静态根目录搬到 `%LOCALAPPDATA%\life-mind-web\` 下再启动，不用手工处理。纯 ASCII 路径则原地跑，不多复制一份。

## 几个必须知道的约定

**身份头只由网关注入。** 前端永远不塞 `userId`，下游服务一律从网关注入的 `LifeMind-User-Id` 取值，并拒收请求体里的 `userId`。agent 直连业务服务时不是自己造身份，而是把网关校验后注入的 `LifeMind-User-Id` / `-User-Roles` / `-User-Scopes` 原样透传——早期版本把 roles 写死成 `user/read`，那等于 agent 自己给自己发通行证。

**路由一律 `lb://`。** 写死 IP 会在多网卡或 VPN 环境下漂到连不通的网段，项目实测漂到过 `100.78.x.x`。单机也统一注册回环地址。

**上传是两段式的。** 请求只等「落盘 + 建行」就返回，文件立刻出现在列表里、状态「解析中」；解析与向量化在后台跑，前端 2s 轮询到落定为止。同步等解析的话，10MB 文档要两分钟一片空白。

**体积上限有三段，必须同时满足：** nginx `client_max_body_size` 40MB > agent `KB_MAX_FILE_MB` 30MB > 前端预校验 30MB。任何一段漏了，用户看到的都是「上传失败」但不知道为什么。

**对话可以中途停，但停是两段式的。** `/chat/stop` 只往 Redis 写一个信号键，图在下一个节点边界读到才转 `interrupt_graph_node`；前端不 abort SSE，否则服务端还在跑、前端已经不知道结果。

**写操作要确认。** 建日程、改账单、删记录这类工具在真正执行前会走 `interrupt` 弹确认卡，用户点确认才落库。确认卡按 id 回查详情，不是把参数原样贴出来。

## 已知限制

- 单机部署，没有做多实例下的分布式锁与限流
- 没有管理员后台，也不打算做——面向个人使用
- 知识库检索走本地 CPU 精排（`bge-reranker-v2-m3`），512 字块约 890ms/对，`retrieve_top_k` 已从 40 收到 12
- 没有数据导出与删除恢复入口
- `kb_ask` 链路没有单独的超时控制，模型卡住时只能等上游超时

## License

Apache License 2.0，见 [LICENSE](LICENSE)。