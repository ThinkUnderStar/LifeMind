# LifeMind

**中文** | [English](README.en.md)

把日程、待办、备忘、账单、健康记录收进一个对话窗口：说一句话就记下，需要时直接问它。

对话只是入口。真正的数据在 MySQL 和五个业务微服务里，模型负责把自然语言翻成一次工具调用，写入前还要你点确认。

<sub>Java 21 · Spring Boot 3.2 · Spring Cloud 2023 · Vue 3 · FastAPI · LangGraph · MySQL 8 · PostgreSQL · Milvus · Redis · RocketMQ</sub>

## 目录

- [它能做什么](#它能做什么)
- [它是怎么工作的](#它是怎么工作的)
- [架构](#架构)
- [快速开始](#快速开始)
- [目录结构](#目录结构)
- [几个必须知道的约定](#几个必须知道的约定)
- [常见问题](#常见问题)
- [已知限制](#已知限制)

## 它能做什么

| 场景 | 你说 | 它做 |
|---|---|---|
| 日程 | 明天下午三点项目评审，提前半小时提醒我 | 建日程 + 建提醒，两次工具调用，各弹一张确认卡 |
| 重复日程 | 每周一三五早上七点跑步 | 建重复规则；改期只影响后续，删可删单次或整条 |
| 待办 | 这周要把接口文档补完，周四前 | 建待办并挂到本周，逾期会在通知里浮出来 |
| 备忘 | 记一下：会议室密码 8021 | 一句话落库，之后按关键词翻 |
| 账单 | 午饭 32，支付宝 | 记一笔并归类；月末出统计，订阅扣费与余额到线会提醒 |
| 健康 | 今天体重 71.2，睡了六个半小时 | 两条记录，一条体重一条睡眠，按周看趋势 |
| 知识库 | （上传 PDF 后）这份合同里违约金怎么约定的 | 在这个会话的库里检索，带出处回答；一个会话一个库 |
| 联网 | 查一下明天杭州的天气 | 需要外部信息时才搜，不是每轮都搜 |

纯对话模式下不绑任何工具，聊什么答什么；工作模式才走「判断 → 规划 → 执行 → 确认」。

## 它是怎么工作的

一轮对话在 LangGraph 里过 **18 个节点**，主干长这样：

```
gate → planner → assemble → llm_node ⇄ approval_gate / run_tool → check_step → finalize → responder
```

| 阶段 | 节点 | 做什么 |
|---|---|---|
| 入场 | `save_human_session_memory` | 用户消息落库 |
| | `generate_task_bind_id` | 给本轮分配任务号，后续每次工具调用都挂在它下面 |
| | `load_plugin_context` | 读已启用的插件和各自提示词。每轮执行一次，不缓存 |
| 分流 | `gate` | 小模型判意图：`0` 违规 / `1` 纯对话 / `2` 要干活 |
| | `violation_reply` | 判为违规时的单独出口，不走后续任何链路 |
| 上下文 | `relevant_user_memories` | 从 PG store 捞跨会话的用户级记忆 |
| | `context_build` | 拼系统提示词。用户显式选了纯对话模式就在这里拐去 `responder`，不进任务链 |
| 规划 | `planner` | 把一句话拆成有序任务清单；拆不出来就把 `type` 改回 `1` |
| | `assemble` | 取下一条待办任务，装配成执行模型看得懂的上下文 |
| 执行 | `llm_node` | 执行模型：产出工具调用，或直接收尾回答 |
| | `approval_gate` | 写操作在这里 `interrupt`，弹确认卡，等用户点 |
| | `run_tool` | 真正调工具，结果回填成 `ToolMessage`，再回到 `llm_node` |
| 收敛 | `check_step` | 还有任务就回 `assemble`，没有了去 `finalize` |
| 收尾 | `finalize` → `responder` | 组织回复；`responder` 不绑任何工具 |
| 落库 | `save_ai_session_memory` → `compress_conversation` | 存回复，超长时压缩历史 |

两个旁路：`interrupt_graph_node` 处理用户中途停止，会跳过后面的正常链只落库；`gate` 判违规时直接走 `violation_reply`。

**46 个工具按插件分包**（日程 21、账单 21、健康 4），聚合在 `PLUGIN_TOOLS`。用户没启用的插件，它的工具连描述都不会出现在提示词里——不是靠模型自觉不去调，而是根本看不见。

**写操作必须过确认卡。** 建日程、改账单、删记录这类工具在 `approval_gate` 被 `interrupt` 拦下，前端弹一张卡；用户点了才进 `run_tool`。卡片是按 id 回查出来的真实详情，不是把参数原样贴一遍——参数可能被模型改写，回查的才是库里的那一行。

**知识库检索在会话内闭环。** 上传的文件解析、切块、向量化后进 Milvus，检索时先向量召回再用本地 `bge-reranker-v2-m3` 精排。可见性靠 `State.kb_context` 控制，未关联知识库的会话拿到的是「未关联」，不是空上下文——否则模型会顺着空串编内容。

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
              ├─► PostgreSQL（LangGraph checkpoint 与 store）
              ├─► Milvus（向量）
              ├─► Redis（停止信号）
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

上面两张是文字版。要看图的话，仓库根目录有一张单页：**[`LifeMind-系统全景.html`](LifeMind-系统全景.html)** —— 左边项目结构、右边 Agent 18 个节点的工作流，双击就能打开，不联网也能看，深色模式跟随系统。

## 快速开始

整条链路是：**起中间件 → 建 7 个库 → 在 Nacos 配 8 份 yaml（agent 另有一份）→ 起 6 个 jar 和 `run.py` → `npm run dev`**。下面五节按这个顺序展开，每节末尾标了这一步最容易踩的地方。

### 1. 中间件

按默认端口起好：MySQL `3306`、Redis `6379`、PostgreSQL `5432`、Milvus `19530`、RocketMQ `9876`、MinIO `9000`、Ollama `11434`。

Nacos 本项目统一用 **18848**（不是 8848），Java 服务和 agent 都指向它，agent 的地址在 `life-mind-agent/.env` 的 `NACOS_SERVER`。

### 2. 建库

```sql
CREATE DATABASE life_mind_account  DEFAULT CHARSET utf8mb4;
CREATE DATABASE life_mind_agent    DEFAULT CHARSET utf8mb4;
CREATE DATABASE life_mind_message  DEFAULT CHARSET utf8mb4;
CREATE DATABASE life_mind_schedule DEFAULT CHARSET utf8mb4;
CREATE DATABASE life_mind_health   DEFAULT CHARSET utf8mb4;
CREATE DATABASE life_mind_bill     DEFAULT CHARSET utf8mb4;

-- agent 的会话记忆在 PostgreSQL，不是 MySQL
CREATE DATABASE life_mind_agent_memory;
```

再执行建表脚本：

- `life-mind-account/src/main/resources/db/create_*.sql`（用户、身份、权限、插件）
- `life-mind-account/sql/plugin_prompt.sql`（插件提示词种子数据）
- `life-mind-agent/sql/` 下的 `knowledge_base.sql`、`create_agent_task.sql` 等

Milvus 需要先建库 `life_mind`，向量维度 `2560`，与嵌入模型对齐。

> **缺口**：`schedule` / `health` / `bill` / `message` 四个服务共 12 张表的 DDL **没有版本化**，目前以实体类的 `@TableName` 为准。换机器时要按实体补建表语句。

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

agent 另有一份 `agent.yaml`（分组见 `.env` 的 `NACOS_GROUP`），覆盖模型地址、数据库 URL、RAG 参数。所有可配字段都列在 `life-mind-agent/app/core/settings.py` 里，每项带默认值和注释。

服务发现分组统一 `LIFE_MIND_GROUP`，全部以 `ephemeral: true` 注册。

> 仓库里各模块的 `application.yaml` 只有服务名和 Nacos 地址，**没有任何业务配置**。换机器时这一步最容易漏，漏了会表现为启动成功但连不上库。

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

> `run.py` 把事件循环换成了 `SelectorEventLoop`。Windows 默认的 Proactor 会让 psycopg3 直接拒连，报 `Psycopg cannot use the 'ProactorEventLoop'`，而且是在构造 checkpoint saver 时就抛，lifespan 里补救已经来不及。

Java 服务注册到 Nacos 需要 30–60 秒，这期间网关会返回 503，不是配错了。

### 5. 前端

```bash
cd life-mind-web
npm install
npm run dev
```

`npm run dev` 走三步：`vite build` 出 `dist` → 把产物同步到 nginx 的静态根目录 → 起 nginx（8088）。**中间没有 Vite dev server**，浏览器拿到的就是最终部署的那份文件，所以不会出现「开发时好好的，一构建就白屏」。

代价是改完代码要重新构建：Ctrl+C 后重跑 `npm run dev`。只想重启 nginx 不动产物，用 `npm run serve`。

nginx 是**必需组件**，不是可选项——它既是静态服务器，也是唯一反代层（`/api` → 网关，`/minio` → MinIO）。找不到会直接报错并列出三个可放的位置，不会静默降级。

浏览器开 **http://localhost:8088**。

> 项目路径含非 ASCII 字符时（本机是「桌面\勿动\LifeMind」），nginx 打不开文件——它内部走 ANSI 版 Win32 API。脚本会自动把 exe 和静态根目录搬到 `%LOCALAPPDATA%\life-mind-web\` 下再启动，不用手工处理。

## 目录结构

```
life-mind-gateway/    # 网关：路由、JWT、身份注入
life-mind-account/    # 账号与插件配置
life-mind-message/    # 通知与提醒投递
life-mind-agent/      # Python：LangGraph 编排 + RAG
  app/agent/          #   图定义、节点、工具装配
  app/agent/tools/    #   按插件分包的工具实现（schedule / bill / health）
  app/rag/            #   memory（会话记忆）+ kb（会话知识库）
  app/client/         #   直连业务服务的 HTTP 客户端
  sql/                #   建表脚本
life-mind-schedule/   # 日程与待办
life-mind-health/     # 健康
life-mind-bill/       # 账单
life-mind-web/        # 前端
  src/views/          #   AppShell / SessionRail / ChatColumn / PanelHost
  src/plugins/        #   插件面板：schedule / bill / health / kb
  src/core/           #   store、viewport、plugin-registry
  nginx/              #   nginx 配置模板
  scripts/serve.mjs   #   构建 + 起 nginx
```

## 几个必须知道的约定

**身份头只由网关注入。** 前端永远不塞 `userId`，下游服务一律从网关注入的 `LifeMind-User-Id` 取值，并拒收请求体里的 `userId`。agent 直连业务服务时不是自己造身份，而是把网关校验后的头原样透传——早期版本把 roles 写死成 `user/read`，那等于 agent 自己给自己发通行证。

**路由一律 `lb://`。** 写死 IP 会在多网卡或 VPN 环境下漂到连不通的网段，项目实测漂到过 `100.78.x.x`。单机也统一注册回环地址。

**上传是两段式的。** 请求只等「落盘 + 建行」就返回，文件立刻出现在列表里、状态「解析中」；解析与向量化在后台跑，前端轮询到落定为止。同步等解析的话，10MB 文档要两分钟一片空白。

**体积上限有三段，必须同时满足：** nginx `client_max_body_size` 40MB > agent `KB_MAX_FILE_MB` 30MB > 前端预校验 30MB。任何一段漏了，用户看到的都是「上传失败」但不知道为什么。

**对话可以中途停，但停是两段式的。** `/chat/stop` 只往 Redis 写一个信号键，图在下一个节点边界读到才转 `interrupt_graph_node`；前端不 abort SSE，否则服务端还在跑、前端已经不知道结果。

**写操作要确认。** 见上文 `approval_gate`。确认卡按 id 回查详情，不是把参数原样贴出来。

**前端 Markdown 样式必须写在全局。** `v-html` 渲染出来的节点没有 `data-v` 属性，写在 `<style scoped>` 里的样式一条都不命中，正文会变成没有段距的纯文本。

## 常见问题

**接口 401，但 token 是对的。** 检查请求是不是绕过了网关直连业务端口。8005、8007 这些服务只认网关注入的 `LifeMind-User-Id`，直连必然 401。

**上传大文件报 413。** 三段上限里有一段落后了。先看 nginx 的 `client_max_body_size`（运行时那份在 `%LOCALAPPDATA%\life-mind-web\nginx\run.conf`，改完要 `-t` 校验再 reload）。

**agent 起不来，日志里是 `ProactorEventLoop`。** 用了 `uvicorn main:app` 而不是 `run.py`。

**nginx 报 `CreateFile() failed` 或首页 500。** 路径里有中文。用 `npm run dev` 启动，脚本会自动搬到 ASCII 路径下跑。

**改 nginx 后前端路由刷新变 403。** SPA 回退很容易顺手写成 `try_files $uri $uri/ /index.html`，但目录存在、又没开 autoindex 时会直接 403。只能写 `$uri`，不能带斜杠。

**知识库第一次提问要等近 10 秒。** 精排模型冷启动。`retrieve_top_k` 已从 40 收到 12，热起来之后是秒级。

**Ollama 整个卡死，`/api/ps` 正常但 `/api/chat` 全挂。** 日志里通常只剩 `invalid option`。直接结束 ollama 进程再从托盘拉起，别等它自己恢复。

## 已知限制

- 单机部署，没有做多实例下的分布式锁与限流
- 没有管理员后台，也不打算做——面向个人使用
- 知识库检索走本地 CPU 精排（`bge-reranker-v2-m3`），512 字块约 890ms/对
- 没有数据导出与删除恢复入口
- `kb_ask` 链路没有单独的超时控制，模型卡住时只能等上游超时
- 自动化测试 27 例，集中在 Java 侧的重复规则展开、通知幂等与序列化配置；agent 的图与前端靠手工回归

## License

Apache License 2.0，见 [LICENSE](LICENSE)。
