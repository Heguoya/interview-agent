# AI 面试 Agent · Interview Agent

面向技术面试的 AI 模拟面试平台：基于 **RAG 知识检索 + LLM 评估**，支持 **出题 → 作答 → 实时评分 → 追问 → 总结报告** 的完整面试闭环。提供 **Web（Vue 3）** 与 **微信小程序（uni-app）** 双端，内置 **免费/付费隔离的计费闸门** 与 **生产级安全基线**。

> **定位双轨**：① Agent 开发实战（RAG / 多 Agent / 计费闸门 / 可观测）；② 面向用户的付费产品。

---

## MVP 能跑起来的最小路径

本项目的核心闭环只需要 **Python + Node** 两个运行时，其余依赖全部可降级：

| 依赖 | 生产默认 | MVP 降级（零外部服务） |
|------|----------|------------------------|
| 数据库 | PostgreSQL 18 + pgvector | **SQLite**（`DB_PATH` 指向 sqlite） |
| 向量库 | pgvector（与业务库合一） | **ChromaDB**（纯本地持久化） |
| LLM | DeepSeek（`DEEPSEEK_API_KEY`） | **规则评分引擎**（无 key 时自动降级，0 成本） |
| 状态/限流 | Redis | **进程内存**（连接失败自动兜底） |

也就是说：**不配任何 key、不装任何外部服务，也能跑通一轮完整面试**（只是评分走规则引擎、检索走本地 ChromaDB）。填入 DeepSeek key 即切换为 LLM 深度评估。

---

## 功能特性

### MVP 核心（已可用）

- **AI 深度评估**：RAG 召回面试知识库，LLM 出题 + 逐题评分 + 综合报告；未配 LLM 时降级到规则引擎（零 LLM 成本）。
- **多轮面试生命周期**：出题 → 作答 → 实时评分 → 追问 → 总结，REST + WebSocket 双通道驱动。
- **RAG 检索管道**：文档加载 → 切分 → 嵌入（bge-small-zh）→ 向量存储 → 检索，支持 ChromaDB / pgvector 双后端。
- **Web 端（Vue 3）**：完整的面试交互界面。

### 进阶可选（各自独立降级，不影响核心）

- **语音交互**：TTS（edge-tts 免费默认）+ ASR（faster-whisper 本地 / Dashscope 云端）。
- **免费/付费隔离**：所有 LLM 调用经 `MeteredLLMClient` 闸门，免费/超额用户自动降级规则评分，控制推理成本。
- **多端覆盖**：uni-app 微信小程序（mp-weixin / H5 / App 同源）。
- **可观测与计量**：用量明细落库（风控 / 计费对账）、限流、会话与状态外置 Redis。

---

## 系统架构

```
┌──────────────┐  ┌──────────────┐  ┌─────────────────┐
│  Web (Vue 3)  │  │  微信小程序    │  │  H5 / App        │
│  Vite :3000   │  │  uni-app      │  │  uni-app         │
└──────┬───────┘  └──────┬───────┘  └────────┬────────┘
       │  HTTP / WebSocket │                  │
       └───────────────────┴──────────────────┘
                            │
                    ┌───────┴────────┐
                    │     Nginx       │  反向代理 + WSS 升级（生产）
                    └───────┬────────┘
                            │
                    ┌───────┴────────────────────────────┐
                    │  FastAPI 后端  :8000                 │
                    │  ├─ api/      REST + WS + Auth       │
                    │  ├─ agent/    面试编排（出题/评分/追问/总结）│
                    │  ├─ rag/      检索管道（chromadb/pgvector）│
                    │  ├─ llm/      MeteredLLMClient 计费闸门  │
                    │  ├─ billing/  权益 + 配额               │
                    │  ├─ voice/    TTS + ASR                │
                    │  └─ db/       SQLAlchemy ORM           │
                    └───────┬────────────────────────────┘
             ┌──────────────┼──────────────────┐
             │              │                  │
       ┌─────┴──────┐  ┌────┴─────┐     ┌──────┴──────┐
       │ PostgreSQL │  │  Redis   │     │  LLM 服务     │
       │ 业务+向量    │  │ 会话/限流 │     │ DeepSeek/本地  │
       │ (pgvector) │  │ /面试状态 │     │ OpenAI 兼容    │
       └────────────┘  └──────────┘     └─────────────┘
        ↑ 生产默认        ↑ 生产默认        ↑ 无 key 时降级规则引擎
        └─ MVP 可降级为 SQLite / ChromaDB / 进程内存
```

**关键决策**

- **向量库**：生产默认 **pgvector**（与业务库 PostgreSQL 合一，`knowledge_embeddings` 表 + `vector(512)` 列 + HNSW 余弦索引）；**ChromaDB 后端保留兼容**，是 MVP 零依赖路径的默认选择。
- **状态外置**：Redis 承载 auth 会话 / token、限流计数、面试会话状态；不可用时自动退回进程内存。PostgreSQL 承载用户 / 会话 / 会员 / 订单 / 用量 / 向量；SQLite 作开发与 MVP 兜底。
- **计费隔离**：`MeteredLLMClient` 在每次 LLM 调用前 `check_quota` → 允许则调用并 `record_usage` 计量，拒绝则返回 `None` 由上层降级规则引擎。免费版与次卡耗尽均不消耗 LLM。

---

## 技术栈

| 层 | 选型 |
|----|------|
| 后端 | FastAPI + WebSocket，SQLAlchemy 2.0（asyncpg / aiosqlite） |
| 向量 | pgvector（生产）/ ChromaDB（MVP 零依赖），bge-small-zh 嵌入 |
| LLM | DeepSeek（主）+ 本地 OpenAI 兼容模型 / Ollama（降级） |
| 缓存/状态 | Redis（redis.asyncio），缺失时进程内存兜底 |
| 数据库 | PostgreSQL 18 + pgvector（业务 + 向量合一），SQLite 兜底 |
| Web 前端 | Vue 3 + Vite |
| 小程序 | uni-app + Vue 3（mp-weixin / h5 / app-plus） |
| 部署 | Docker Compose + Nginx 反向代理 |

---

## 项目结构

```
interview-web/
├── backend/                 # FastAPI 后端
│   ├── main.py              # 入口（uvicorn，默认 :8000，含组件级降级启动）
│   ├── config.py            # 配置（环境变量 + .env）
│   ├── api/                 # REST + WebSocket + Auth（interview/auth/history/billing）
│   ├── agent/               # 面试 Agent（出题/评分/追问/总结/状态编排/规则降级）
│   ├── rag/                 # 文档加载→切分→嵌入→向量存储→检索→灌库(index_builder)
│   ├── llm/                 # LLM 客户端 + MeteredLLMClient 计费闸门
│   ├── billing/             # entitlement（权益目录）+ quota（配额闸门）+ wx_pay
│   ├── voice/               # TTS（edge-tts）+ ASR（faster-whisper / Dashscope）
│   ├── db/                  # SQLAlchemy 模型 + 异步引擎
│   ├── rate_limiter.py      # 基于 Redis 的限流
│   ├── observability.py     # 指标 / 缓存（SQLite 持久）
│   ├── tests/               # pytest 单测 + 端到端脚本
│   └── requirements.txt
├── frontend/                # Web 前端（Vue 3 + Vite，:3000）
├── miniapp/                 # uni-app 多端（微信小程序 / H5 / App）
├── nginx/                   # Nginx 反向代理配置
├── docker-compose.yml       # Docker 编排（postgres + redis + backend + frontend）
└── docs/                    # 部署与规划文档（DEPLOY.md / GO-LIVE-CHECKLIST.md 等）
```

---

## 快速开始

### 路径 A：最小可跑（零外部服务，推荐先跑通）

**前置**：Python 3.11+、Node 18+。

```bash
# 1. 后端
cd backend
python -m venv .venv && source .venv/Scripts/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. 配置（最小可跑只需这几项，其余走降级）
cp .env.example .env
#   关键两行：
#   VECTOR_BACKEND=chromadb              # 零依赖向量库
#   DB_PATH=sqlite+aiosqlite:///./data/interview.db   # SQLite 兜底，无需 PG
#   可选（填入即切换 LLM 深度评估，不填则规则评分）：
#   DEEPSEEK_API_KEY=sk-xxx

# 3. 启动
python main.py                    # 默认 :8000，可用 --port 自定义
```

健康检查：`curl http://localhost:8000/health` → 应返回 `"status": "ok"`。

```bash
# 4. 灌入知识库（RAG 检索生效前置；首次会从 HuggingFace 下载嵌入模型）
python -m rag.index_builder --repo ./knowledge --backend chromadb
#   ./knowledge 目录默认无 Markdown 语料，放入你的面试笔记后执行本命令即可
```

```bash
# 5. Web 前端（另开终端）
cd frontend
npm install
npm run dev                       # http://localhost:3000
```

> 说明：`requirements.txt` 为完整依赖（含语音/向量/微信支付）。若只想跑核心面试，仍建议全量安装——RAG 的 `sentence-transformers` 与 `chromadb` 是核心必需项。

### 路径 B：生产部署（Docker Compose）

```bash
cp .env.docker .env        # 填 DEEPSEEK_API_KEY / CORS_ALLOW_ORIGINS / WX_APPID 等
docker compose up -d --build
curl http://localhost/health
```

一键拉起 PostgreSQL(pgvector) + Redis + 后端 + Nginx 前端，详见 [`docs/DEPLOY.md`](docs/DEPLOY.md)。

### 微信小程序（进阶，可选）

```bash
cd miniapp
npm install
npm run dev:mp-weixin          # 开发者工具导入 miniapp/dist/dev/mp-weixin
```

小程序需在 `manifest.json` 配置 AppID，并在微信公众平台登记 request / socket 合法域名（须 HTTPS）。

---

## 配置参考

| 环境变量 | 默认 | 说明 | MVP 必需 |
|----------|------|------|:--------:|
| `VECTOR_BACKEND` | `pgvector` | `chromadb`（零依赖）/ `pgvector`（生产）/ `redis` | ✅ 设 `chromadb` |
| `DB_PATH` | PG 连接串 | SQLAlchemy 异步 URL；MVP 用 `sqlite+aiosqlite:///./data/interview.db` | ✅ 设 SQLite |
| `DEEPSEEK_API_KEY` | `""` | DeepSeek 密钥；留空自动降级规则评分 | ⬜ |
| `LLM_PROVIDER` | `deepseek` | `deepseek` / `ollama` / `local` | ⬜ |
| `EMBEDDING_MODEL` | `BAAI/bge-small-zh-v1.5` | 嵌入模型（首次自动下载） | ✅ 默认即可 |
| `REDIS_URL` | `redis://127.0.0.1:6379/0` | Redis 连接；缺失自动内存兜底 | ⬜ |
| `CORS_ALLOW_ORIGINS` | `*` | 生产必须改为具体域名 | ⬜ |
| `WX_APPID` / `WX_SECRET` | `""` | 微信登录（可选） | ⬜ |
| `DEV_MODE` | `false` | `true` 允许本地免鉴权 mock（仅开发） | ⬜ |

完整配置项见 `backend/.env.example`。

---

## 计费与配额模型（进阶）

权益目录集中在 `billing/entitlement.py`（单一事实来源），`billing/quota.py` 是决策闸门：

| 套餐 | 计费模型 | LLM | 额度 |
|------|----------|-----|------|
| 免费版 | free | ❌ | 规则评分；每日问答上限 3 |
| 按次包·10次 | credits | ✅ | 10 次，用尽降级免费 |
| 基础会员·月付 | subscription | ✅ | 每日 20 题 |
| 专业会员·月付 | subscription | ✅ | 语音 + 简历定制，不限每日 |
| 终身会员 | lifetime | ✅ | 公平用量每日 50 题 |

调用链：`MeteredLLMClient.generate` → `check_quota`（DB 行锁 + 用量计数）→ 允许则调用 LLM → `record_usage` 写用量并扣次卡。匿名调用一律拒绝；系统内部调用显式 `system=True` 绕过闸门。

---

## 安全基线（已落地）

- 路径穿越修复（`/api/knowledge/doc` 经 `sanitize_path` 校验）。
- 历史接口按 `user_id` 隔离，杜绝越权读/删他人记录。
- 知识库 / 语音接口强制鉴权，杜绝匿名白嫖算力。
- 登录与敏感接口限流（`rate_limit_auth` / `rate_limit_api`）。
- CORS 收敛（`*` + credentials 组合禁用，生产必须显式域名）；`/health` 不回显连接串等敏感信息。

---

## 测试

```bash
cd backend
pytest tests/test_billing.py -v        # 计费/配额单测（27 例，离线 SQLite，秒级）
python tests/test_e2e.py               # 端到端脚本（文档→切分→索引→检索→Agent→鉴权→安全）
```

`tests/test_billing.py` 覆盖：权益目录完整性、配额闸门（免费拒绝 / 次卡余额与耗尽 / 订阅每日上限 / 终身公平用量 / 计量扣减）、`MeteredLLMClient`（匿名拦截 / 系统放行 / 免费降级 / 付费放行并计量）。

---

## MVP 与完整版的范围边界

| 模块 | 状态 | 说明 |
|------|:----:|------|
| 面试闭环（出题/评分/追问/总结） | ✅ 核心 | 依赖 RAG + LLM（可降级） |
| RAG 检索（chromadb / pgvector） | ✅ 核心 | 双后端，MVP 用 chromadb |
| Vue 3 Web 端 | ✅ 核心 | 完整面试交互 |
| 规则评分降级 | ✅ 核心 | 零 LLM 成本兜底 |
| 计费 / 配额 / 会员 | ✅ 进阶 | 代码已就位，可 mock 激活 |
| 语音 TTS / ASR | ✅ 进阶 | 各自独立降级 |
| 微信小程序 | ⚠️ 迭代中 | 语音识别与部分页面仍在完善 |
| 微信支付真实联调 | ⬜ 待接入 | 需商户号 + 平台证书 |

**路线图**：微信支付真实联调（Phase 6）→ 知识库语料灌入与检索效果验证 → 小程序端补全 → 公网部署（ICP + 域名）。

---

## 许可证

[MIT](LICENSE)
