# AI 面试 Agent 生产级改造方案 v2.1

> 日期：2026-07-08（v2.1 更新，基于 plan review 修正）
> 基于：`AI面试Agent完整规划方案.md` + 代码复审（23 项问题逐一核实）+ plan review（`2026-07-07-plan-review.md`）
> 约束：纯独立开发，每周 8-10h
> 目标：从当前状态推进到 Phase 1 MVP 可上线（付费走手动激活/测试模式，真实微信支付延后）

---

## v2.1 plan review 修正（为何改）

基于 `docs/plans/2026-07-07-plan-review.md` 的逐条核验，对 v2 做以下修正：

| 来源 | 问题 | v2.1 处理 |
|------|------|----------|
| C1 | Phase 1.1 async `validate_token` 引用不存在的 `record.data`（`Session` 模型无 `data` 列） | 改走「启动加载」轻量路线，`validate_token` 保持 sync，不再有该引用 |
| C2 | `validate_token` 改 async 后漏标 `ws_interview`/`refresh_session` 两处调用点 | 因 C1 改 sync 路线，**彻底消除 async ripple，无需改任何调用点** |
| I1 | Phase 4「pgvector」实为「SQLite→PostgreSQL 全量迁移」，6h 严重不足 | 拆为 4a（持久层迁 PG，5h）+ 4b（pgvector，6h），共 11h |
| I2 | 微信支付 v3 仅 4h 严重不足 | Phase 1 MVP 改「手动激活/测试模式」，真实 `wx_callback` 延后到 Phase 6（独立里程碑） |
| M5 | docstring 仍含硬编码路径，grep 验收会失败 | Phase 0.5 一并清理 docstring |
| M6 | `_: bool = Depends(rate_limit_api)` 类型标注错位 | 改为 `_: None` |
| M7 | RedisRateLimiter 注入方式缺失 | Phase 1.4 补 `request.app.state.services` 取 redis |
| M8 | Phase 5.1 双 executor / 事件循环脆弱 | 改 `asyncio.to_thread(self.llm._sync_call, ...)` |
| M9 | 周级排期与阶段工时对不齐 | 重排周表，累计显式标注 ~54h |
| M10 | `db/models.py` 有死代码 sync `init_db` | Phase 5.3 清理 |

> v2 审计中 11 项关键 claim 全部与实际代码一致，本方案事实基础不变，仅修正上述设计/估算缺陷。

---

## v2 审计更新（vs v1）

自 v1 方案以来，代码有以下变更：

### ✅ 已完成的修复（2 项）

| # | 问题 | 修复方式 | 证据 |
|---|------|---------|------|
| 7 | History 全内存 | 迁移到 PG ORM（`InterviewSession` 表 + aiosqlite 异步查询） | `history.py` 全重写，`_history: Dict` 已移除 |
| 19 | answer_evaluator 同步阻塞 | `_call_llm_sync` → `_call_llm_async`，sync-only LLM 走 `run_in_executor` | `answer_evaluator.py:116-133` |

### ⚠️ 部分修复但有隐藏缺陷（3 项，必须处理）

| # | 问题 | 已做 | 隐藏缺陷 | 修复方式 |
|---|------|------|---------|---------|
| 6 | Auth session 全内存 | 新增 `_persist_session()` 写 DB + `Session` ORM 模型 | **`_load_sessions_cache()` 定义了但从未被调用** → 重启后缓存为空，`validate_token` 只查内存不查 DB，上个进程的 token 全失效 | **v2.1：在 `main.py` lifespan 调 `_load_sessions_cache()`（轻量路线，validate_token 不动）** |
| 8 | Orchestrator session 全内存 | `start_interview`/`submit_answer` 持久化到 `InterviewSession`/`QuestionRecord` 表 | 运行时 `InterviewState` 仍只在内存 → **进程重启后进行中的面试无法恢复** | `InterviewState` 序列化到 Redis Hash |
| 9 | 限流器内存版 | — | **比 v1 更严重：`rate_limit_api`/`rate_limit_auth` 定义了但无任何路由 `Depends()` 引用** → 限流完全没生效 | 接入路由 + 迁 Redis |

### 其他变化

| # | 问题 | v1 状态 | v2 状态 |
|---|------|--------|--------|
| 5 | 硬编码路径 | config.py 有 | config.py 已清理，但**漂移到** `local_openai.py:143`、`index_builder.py:119`、`.env.example:22`（docstring 亦含，见 M5） |
| 15 | rule_followup | 不存在 | 仍无独立模块，但 `follow_up.py:58-63` **内联**了规则降级 |
| 20 | OllamaLLM 阻塞 | invoke 同步 | 新增 `async generate()` 包装，但 `follow_up.py:48`、`summarizer.py:119` **仍直接同步调 invoke** |
| 22 | rag_agent 遗留 | 根目录 | 移到 `archive/rag_agent_v3.py`（活跃代码已隔离） |
| 23 | print() 残留 | 多处 | 核心模块已清理，`rag/chunker.py`、`rag/document_loader.py`、`rag/index_builder.py` 仍有 |

### 新增发现（2 项重要缺陷）

1. **限流器完全未接入**（见 #9 上方）— 所有端点含 `/api/auth/send-sms` 均无速率限制
2. **`_load_sessions_cache()` 从未调用**（见 #6 上方）— auth DB 持久化名存实亡

---

## 阶段总览（v2.1）

| 阶段 | 主题 | v2 工时 | v2.1 工时 | 变化原因 |
|------|------|--------|----------|---------|
| Phase 0 | 安全加固 | 5h | **5h** | 不变 |
| Phase 1 | 状态外置 | 10h | **9.5h** | 1.1 改轻量路线减 0.5h；其余不变 |
| Phase 2 | 计费闸门 | 18h | **16h** | 2.8 真实微信支付延后（手动激活），减 2h |
| Phase 3 | 降级引擎 | 8.5h | **8.5h** | 不变 |
| Phase 4a（新增） | 持久层迁 PostgreSQL | — | **5h** | review I1：当前是 SQLite，pgvector 必须跑在 PG |
| Phase 4b | pgvector 迁移 | 6h | **6h** | 原 Phase 4，依赖 4a |
| Phase 5 | 可靠性补丁 | 4h | **4h** | 不变 |
| Phase 6（新增·延后） | 真实微信支付 | — | **≥1 周** | review I2：MVP 之后独立里程碑 |
| **合计（MVP）** | | **51.5h** | **~54h** | 净增 ~2.5h（PG 迁移重估） |

---

## Phase 0：安全加固（5h · W2）

### 0.1 强制认证注入（1.5h）

**问题**：`submit_answer` / `get_summary` / `get_state` 三个端点无认证（`interview.py:86-118`）。

**改动**：`backend/api/interview.py`

```python
# 三个函数体内开头各加一行：
async def submit_answer(iid: str, req: SubmitAnswerRequest, request: Request):
    from api.deps import get_current_user
    await get_current_user(request)          # ← 新增
    services = await get_services(request)
    ...

# get_summary 和 get_state 同理
```

### 0.2 Dev Mode 安全收紧（1h）

**问题**：`deps.py:14` 无 WX_APPID+SMS_PROVIDER 时全局放行。

**改动**：`backend/api/deps.py`

```python
# 第 14 行改为显式环境变量控制
DEV_MODE = os.getenv("DEV_MODE", "false").lower() == "true"

# get_current_user 中 Dev Mode 加 localhost 限制
async def get_current_user(request: Request) -> dict:
    if DEV_MODE:
        client_host = request.client.host if request.client else ""
        if client_host not in ("127.0.0.1", "::1", "localhost"):
            raise HTTPException(403, "Dev mode 仅允许本地访问")
        return {"user_id": "dev_user", "auth_type": "dev"}
    ...
```

### 0.3 WebSocket 加认证（0.5h）

**问题**：`interview.py:136` 的 `ws_interview` 无 token 校验。

**改动**：`backend/api/interview.py`

```python
@router.websocket("/ws/interview/{iid}")
async def ws_interview(ws: WebSocket, iid: str):
    token = ws.query_params.get("token", "")
    if not token:
        await ws.close(code=4001, reason="缺少认证 token")
        return
    from api.auth import validate_token
    session = validate_token(token)   # 注意：validate_token 保持 SYNC（v2.1 轻量路线）
    if not session:
        await ws.close(code=4001, reason="token 无效或已过期")
        return
    await ws_manager.connect(ws, iid)
    ...
```

### 0.4 SMS dev mode 收紧（0.5h）

**问题**：`auth.py:237-256` 无 SMS_PROVIDER 时接受任意 6 位码。

**改动**：`backend/api/auth.py`

```python
# sms_login 函数中，无 provider 分支改为：
if not sms_provider:
    if code != "888888":
        raise HTTPException(400, "验证码错误")
    logger.warning("[DEV] SMS login: phone=%s", phone)
```

### 0.5 硬编码路径清理（1h）

**问题**：路径从 config.py 漂移到 3 个文件 + 其 docstring。

**改动**：
- `backend/llm/local_openai.py:143` — `"http://192.168.1.21:9999/v1"` → `os.getenv("LOCAL_LLM_BASE_URL", "http://localhost:11434/v1")`
- `backend/llm/local_openai.py:9` docstring — `base_url="http://192.168.1.21:9999/v1"` → `base_url="http://localhost:11434/v1"`
- `backend/rag/index_builder.py:119` — `default="D:/Evan/study-project/interview"` → `default=os.getenv("REPO_ROOT", "./knowledge")`
- `backend/rag/index_builder.py:5-7` docstring — `D:/Evan/study-project/interview` → `./knowledge`
- `backend/.env.example:22` — `REPO_ROOT=D:/Evan/study-project/interview` → `REPO_ROOT=./knowledge`

### 0.6 限流器接入路由（0.5h）

**问题**：`rate_limit_api`/`rate_limit_auth` 定义了但无路由引用。

**改动**：`backend/api/interview.py` + `backend/api/auth.py`

```python
# interview.py — 所有端点加 Depends（注意类型标注用 None，M6 修正）
from rate_limiter import rate_limit_api

@router.post("/api/interview/start")
async def start_interview(req: StartInterviewRequest, request: Request,
                          _: None = Depends(rate_limit_api)):
    ...

# auth.py — send-sms 加更严格的限流
from rate_limiter import rate_limit_auth

@router.post("/send-sms")
async def send_sms(req: SendSmsRequest, _: None = Depends(rate_limit_auth)):
    ...
```

**验收**：
- [ ] 无 token 请求 `/api/interview/{iid}/answer` 返回 401
- [ ] DEV_MODE 未设置时所有接口返回 401
- [ ] WebSocket 无 token 连接被拒（code 4001）
- [ ] SMS dev mode 仅接受 888888
- [ ] `grep -rn "192.168.1.21" backend/ --include="*.py"` 无结果（.env.example 除外）
- [ ] `grep -rn "D:/Evan" backend/ --include="*.py"` 无结果（.env.example 除外）
- [ ] 高频请求 `/api/auth/send-sms` 被限流（429）

---

## Phase 1：状态外置修复 + Redis（9.5h · W3-W4）

### 1.1 修复 _load_sessions_cache 未调用（0.5h）— v2.1 轻量路线

**问题**：`auth.py:53-81` 定义了 `_load_sessions_cache()` 但从未被调用，导致重启后内存缓存为空、`validate_token` 只查内存不查 DB，上个进程的 token 全失效（DB 持久化名存实亡）。

**路线选择（v2.1 修正 C1/C2）**：采用「启动加载」轻量方案——只在 `main.py` lifespan 调一次 `_load_sessions_cache()`，`validate_token` **保持 sync 不动**，零 ripple（不引入 async 改造带来的多调用点回归风险）。Redis 接入后（Phase 1.3）可再加活跃 token 镜像，但非必须。

**改动**：`backend/main.py` lifespan（DB init 之后）

```python
try:
    from api.auth import _load_sessions_cache
    await _load_sessions_cache()
    logger.info("[init] Auth sessions loaded from DB")
except Exception as e:
    logger.warning("[init] Session cache load failed: %s", e)
```

**回归测试（手动）**：
- 启动服务 → 用 `/api/auth/wx-login` 或 `/sms-login` 拿 token → **重启服务** → 用该 token 调 `/api/auth/me` 仍返回 200（不再 401）。

### 1.2 Orchestrator 运行时状态迁 Redis（5h）

**问题**：`orchestrator.py:31` 的 `self._sessions: Dict` 仍是纯内存，重启后进行中面试丢失。

**改动**：`backend/agent/orchestrator.py`

```python
import redis.asyncio as aioredis
import json

class InterviewOrchestrator:
    def __init__(self, ..., redis_client: aioredis.Redis = None):
        self.redis = redis_client
        self.session_ttl = session_ttl_seconds
        # 内存 dict 仅作为 Redis 不可用时的 fallback
        self._local_sessions: Dict[str, Tuple[InterviewState, float]] = {}

    async def start_interview(self, interview_id, config, user_id="dev_user"):
        state = InterviewState(config=config, user_id=user_id, ...)
        if self.redis:
            await self.redis.setex(
                f"interview:{interview_id}",
                self.session_ttl,
                state.json()
            )
        else:
            self._local_sessions[interview_id] = (state, time.time())
        # DB 持久化（已有逻辑保留）
        ...

    async def _get_state(self, interview_id) -> Optional[InterviewState]:
        if self.redis:
            data = await self.redis.get(f"interview:{interview_id}")
            if data:
                return InterviewState.parse_raw(data)
        # fallback 内存
        entry = self._local_sessions.get(interview_id)
        if entry:
            return entry[0]
        return None

    async def _save_state(self, interview_id, state):
        if self.redis:
            await self.redis.setex(
                f"interview:{interview_id}",
                self.session_ttl,
                state.json()
            )
        else:
            self._local_sessions[interview_id] = (state, time.time())
```

**所有读 session 的地方改调 `_get_state`，写的地方改调 `_save_state`。**

### 1.3 main.py 接入 Redis（1h）

**改动**：`backend/main.py` lifespan

```python
try:
    import redis.asyncio as aioredis
    redis_client = aioredis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"))
    await redis_client.ping()
    services["redis"] = redis_client
    logger.info("[init] Redis: OK")
except Exception as e:
    app.state.init_errors["redis"] = str(e)
    logger.error("[init] Redis FAILED: %s", e)

# orchestrator 初始化时传入
orchestrator = InterviewOrchestrator(
    ...,
    redis_client=redis_client,
)
```

### 1.4 限流器迁 Redis（2h）— v2.1 补注入方式（M7）

**改动**：`backend/rate_limiter.py`

```python
class RedisRateLimiter:
    def __init__(self, redis_client):
        self.redis = redis_client

    async def check(self, key: str, limit: int, window: int) -> bool:
        bucket = f"rate:{key}"
        current = await self.redis.incr(bucket)
        if current == 1:
            await self.redis.expire(bucket, window)
        return current <= limit


# 修改 rate_limit_api / rate_limit_auth：从 request.app.state.services 取 redis
def rate_limit_api(request: Request) -> Optional[JSONResponse]:
    """FastAPI dependency: reject if the client exceeded 120 req/min."""
    redis = getattr(request.app.state, "services", {}).get("redis")
    key = request.client.host if request.client else "unknown"
    if redis is not None:
        # 同步依赖内跑异步检查（FastAPI 同步依赖会被丢进线程池，这里用 run_coroutine）
        import asyncio
        try:
            loop = asyncio.get_running_loop()
            allowed = loop.run_until_complete(RedisRateLimiter(redis).check(key, 120, 60))
        except RuntimeError:
            allowed = True  # 无事件循环时放行（启动期探测）
    else:
        allowed = _api_limiter.is_allowed(key)  # 无 redis 时回退内存版
    if not allowed:
        raise HTTPException(429, "请求过于频繁，请稍后再试")
    return None


def rate_limit_auth(request: Request) -> Optional[JSONResponse]:
    """FastAPI dependency: stricter limit for auth endpoints (10/min)."""
    redis = getattr(request.app.state, "services", {}).get("redis")
    key = request.client.host if request.client else "unknown"
    if redis is not None:
        import asyncio
        try:
            loop = asyncio.get_running_loop()
            allowed = loop.run_until_complete(RedisRateLimiter(redis).check(key, 10, 60))
        except RuntimeError:
            allowed = True
    else:
        allowed = _auth_limiter.is_allowed(key)
    if not allowed:
        raise HTTPException(429, "登录请求过于频繁，请稍后再试")
    return None
```

> **注**：同步依赖里跑异步 redis 检查用 `loop.run_until_complete` 是权宜之计；若后续把 `rate_limit_*` 改为 `async def`，可直接 `await`，更干净。当前保持与现有 `def` 签名兼容。

### 1.5 rag/ 模块 print → logger（1h）

**改动**：`backend/rag/chunker.py`、`backend/rag/document_loader.py`、`backend/rag/index_builder.py`

将所有 `print(...)` 替换为 `logger.info(...)` 或 `logger.debug(...)`。

**验收**：
- [ ] 重启服务后已登录用户的 token 仍有效（_load_sessions_cache 生效）
- [ ] 重启服务后进行中的面试可恢复（Redis 持有 InterviewState）
- [ ] `gunicorn -w 4` 多 worker 下 session 一致
- [ ] 高频请求被限流（多 worker 下计数准确）
- [ ] `grep -rn "^\s*print(" backend/rag/` 无结果

---

## Phase 2：计费闸门（16h · W4-W5）

> 真实微信支付延后到 Phase 6（review I2）。本阶段只做计费框架 + 手动激活/测试模式，足以在 MVP 验证付费意愿。

### 2.1 新建 billing/entitlement.py（2h）
从规划方案 §3.3.1 复制 Plan dataclass + PLAN_CATALOG。

### 2.2 新建 billing/quota.py（3h）
从规划方案 §3.3.3 复制 QuotaDecision + check_quota + record_usage。

### 2.3 新建 billing/__init__.py（0.5h）

### 2.4 db/models.py 追加三表（1h）
追加 Membership / Order / UsageLog。

### 2.5 新建 llm/metered_client.py（3h）
包装 real_llm，调用前 check_quota，调用后 record_usage + tiktoken 计量。

### 2.6 main.py 集成 MeteredLLMClient（1.5h）
LLM 初始化后包一层 MeteredLLMClient。

### 2.7 orchestrator.py 入口加闸门（2h）
start_interview / submit_answer 加 check_quota 调用。

### 2.8 新建 api/billing.py（2h）— v2.1 延后真实支付（I2）

`plans` / `create_order` / `activate` 三个接口。**真实微信支付 `wx_callback` 延后到 Phase 6。**

```python
# backend/api/billing.py
@router.get("/plans")
async def get_plans():
    from billing.entitlement import PLAN_CATALOG
    return [p.to_dict() for p in PLAN_CATALOG.values()]

@router.post("/create_order")
async def create_order(req: CreateOrderRequest, request: Request):
    # 生成 Order（status=pending），MVP 阶段返回模拟支付链接/二维码占位
    # 真实微信支付下单放到 Phase 6
    ...

@router.post("/activate")
async def activate_membership(req: ActivateRequest, request: Request):
    # 凭后台生成的激活码（或测试模式）直接开通会员，写 Membership 表
    # 这是 MVP 阶段让用户真正"用上付费能力"的桥接方案
    ...
```

### 2.9 answer_evaluator.py 接入降级路径（1h）
`result is None` → 调 rule_evaluator.evaluate()。

**验收**：
- [ ] 免费用户 LLM 调用返回 None → 走规则评分
- [ ] 付费用户 LLM 调用正常 + usage_log 有记录
- [ ] `/api/billing/plans` 返回 5 个 plan
- [ ] 超配额自动降级不报错
- [ ] `/api/billing/activate` 用测试激活码可开通会员并写 Membership

---

## Phase 3：降级引擎（8.5h · W6）

### 3.1 新建 agent/rule_evaluator.py（3h）
从规划方案 §3.4.2 复制完整 RuleEvaluator（TF-IDF cosine + 关键词 + 结构 + 反馈）。新增依赖 `scikit-learn`。

### 3.2 抽出 agent/rule_followup.py（0.5h）
将 `follow_up.py:58-63` 的内联 `_rule_follow_up` 抽为独立模块，扩充模板池（从规划方案 §3.4.3 复制 5 条模板）。

### 3.3 新建 scripts/build_free_question_bank.py（2h）
从规划方案 §3.4.1 复制离线题库构建脚本。首次跑 100 题人工抽检。

### 3.4 main.py 集成 RuleEvaluator（1h）
创建 RuleEvaluator 实例，传入 AnswerEvaluator。

### 3.5 observability 加 evaluator 字段（0.5h）
`eval_traces` 表加 `evaluator TEXT` 列，`_ALLOWED_COLUMNS` 白名单同步更新。

### 3.6 题库人工抽检（1.5h）
Java P5/P6 × 50 题，检查题目质量 + 参考答案准确性 + RuleEvaluator 评分相关性。

**验收**：
- [ ] 免费用户出题不调 LLM
- [ ] RuleEvaluator 评分与 LLM 相关性 > 0.6
- [ ] 追问在 score 40-85 区间触发
- [ ] 题库 ≥ 100 题通过抽检

---

## Phase 4：持久层迁 PostgreSQL + pgvector（11h · W3）

> **v2.1 修正（review I1）**：原方案把 pgvector 当成「仅换向量库」（6h），但实际当前持久层是 **SQLite**（`db/database.py:21` 默认 `sqlite+aiosqlite`）。pgvector 只能跑在 PostgreSQL，故本阶段实为 **SQLite→PostgreSQL 全量迁移** + 向量库切换。拆为 4a/4b 并重估工时。

### 4a 持久层迁 PostgreSQL（5h）

**4a.1 准备 Postgres 实例 + 启用扩展（1h）**
- 起一个 Postgres 实例（本地 docker 或云），建库 `interview_agent`
- 执行 `CREATE EXTENSION IF NOT EXISTS vector;`（pgvector 与业务表同库）
- 安装依赖：`pip install asyncpg`

**4a.2 切换 DB URL（0.5h）**
- `backend/db/database.py:21` `get_db_url()` 保持读 `DB_PATH`，默认保留 SQLite 以便本地开发：
  ```python
  def get_db_url() -> str:
      return os.getenv("DB_PATH", "sqlite+aiosqlite:///./data/interview_history.db")
  ```
- 生产 `.env`：`DB_PATH=postgresql+asyncpg://user:pwd@host:5432/interview_agent`
- ORM 层已是 `create_async_engine` + `async_sessionmaker`，Postgres 兼容，**无需改模型**

**4a.3 数据迁移脚本（2h）**
- `scripts/migrate_sqlite_to_pg.py`：用 `sqlite3` 读旧库 → 逐表 upsert 到 PG（注意 JSON 列 `tech_stack`/`missing_points`/`summary_json` 与 datetime 时区）
- 先在小数据集（`interview_sessions` 前 50 行）验证字段映射，再全量

**4a.4 PG 回归（1.5h）**
- 起服务连 PG，跑一遍：登录→开始面试→提交→总结→查历史
- 重点验证：JSON 列读写、datetime 存储、自增主键（`QuestionRecord.id`）

**验收（4a）**：
- [ ] `DB_PATH` 指向 PG 时启动正常，四表 + users 自动建表
- [ ] `CREATE EXTENSION vector` 已执行
- [ ] 旧 SQLite 数据成功迁移，条数一致
- [ ] 全流程回归通过

### 4b pgvector 向量库迁移（6h）

**4b.1 安装依赖（0.5h）**
`pip install pgvector`

**4b.2 新建 PgVectorStore 类（3h）**
`rag/vector_store.py` 新增 `PgVectorStore`，与 `ChromaVectorStore` 接口一致（`add` / `query` / `count`）。向量列用 `pgvector` 的 `Vector` 类型，建 IVFFlat 索引。

**4b.3 数据迁移脚本（1h）**
`scripts/migrate_chroma_to_pgvector.py`：读 Chroma 集合 → 写 PG 向量表

**4b.4 config.py 切换 backend（0.5h）**
`VECTOR_STORE_BACKEND=pgvector`

**4b.5 联调验证（1h）**
10 个 query 的 top-5 重合率 > 80%（与 Chroma 对比）

**验收（4b）**：
- [ ] `VECTOR_STORE_BACKEND=pgvector` 启动正常
- [ ] top-5 重合率 > 80%
- [ ] ChromaDB 依赖可移除

---

## Phase 5：可靠性补丁（4h · W4）

### 5.1 follow_up.py / summarizer.py 同步调用修复（1.5h）— v2.1 修正双 executor（M8）

**问题**：`follow_up.py:48` 和 `summarizer.py:119` 仍直接同步调 `self.llm.invoke()`，阻塞事件循环。

**改动**（v2.1：优先走 async `generate`，兜底用 `asyncio.to_thread` 调客户端的纯同步 `_sync_call`，避免在 worker 线程里再 `asyncio.get_event_loop()` 导致 RuntimeError）：

```python
# follow_up.py — 仿 answer_evaluator.py 的 _call_llm_async 模式
async def _call_llm_async(self, prompt: str) -> str:
    if hasattr(self.llm, 'generate'):
        return str(await self.llm.generate(prompt, system_prompt=FOLLOWUP_SYSTEM_PROMPT))
    if hasattr(self.llm, '_sync_call'):
        return str(await asyncio.to_thread(self.llm._sync_call, prompt, FOLLOWUP_SYSTEM_PROMPT))
    if hasattr(self.llm, 'invoke'):
        return str(await asyncio.to_thread(self.llm.invoke, prompt, FOLLOWUP_SYSTEM_PROMPT))
    raise RuntimeError("LLM client has no usable interface")

# generate() 方法中调 await self._call_llm_async(prompt)
# summarizer.py 同理（用 SUMMARY_SYSTEM_PROMPT）
```

### 5.2 LLM 调用加重试（2h）

**问题**：`deepseek.py:60-73` 和 `local_openai.py:54-67` 失败立即返回空串，无重试。

**改动**：`backend/llm/deepseek.py`

```python
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

class DeepSeekClient:
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.HTTPStatusError)),
        reraise=True,
    )
    async def generate(self, prompt: str, system_prompt: str = "") -> str:
        messages = self._build_messages(prompt, system_prompt)
        resp = await self._client.chat.completions.create(...)
        return resp.choices[0].message.content or ""
```

`local_openai.py` 同理。新增依赖 `tenacity`。

### 5.3 清理 archive/ 和遗留代码（0.5h）— v2.1 含 M10

**改动**：
- 确认 `archive/rag_agent_v3.py` 不再被任何模块 import（已确认）
- 删除该文件，或添加 README 说明归档原因
- `document_loader.py` 的 `EXCLUDE_PATTERNS` 可移除 `archive` 条目
- **（M10）删除 `db/models.py:74` 的 sync `init_db`**——与 `db/database.py:24` 的 async `init_db` 重复，且未被调用（死代码）

**验收**：
- [ ] `follow_up.py` 和 `summarizer.py` 无同步 `invoke()` 调用
- [ ] LLM 临时网络错误自动重试（3 次内）
- [ ] `grep -rn "invoke(" backend/agent/ --include="*.py"` 无直接同步调用
- [ ] `grep -rn "def init_db" backend/db/models.py` 无结果（仅保留 async 版）

---

## Phase 6（延后·MVP 之后）：真实微信支付（≥1 周）

> **review I2**：微信支付 v3 需要 APIv3 密钥、平台证书下载与轮换、回调签名验签、订单幂等、退款与对账，工作量 ≥ 1 周且外部依赖高。Phase 1 MVP 用 Phase 2.8 的「手动激活/测试模式」先验证付费意愿，真实支付作为独立里程碑在 MVP 上线后推进。

- 6.1 申请微信支付商户号 + 配置 APIv3 密钥
- 6.2 `api/billing.py` 补 `create_order` 真实下单（JSAPI/小程序支付）
- 6.3 实现 `wx_callback`：平台证书验签 + 订单状态机 + 幂等
- 6.4 退款流程 + 定期对账脚本
- 6.5 端到端联调（沙箱 + 真实小额）

---

## 执行顺序与依赖（v2.1）

```
Phase 0 (安全,5h) ──► Phase 1 (状态外置,9.5h) ──┬──► Phase 2 (计费,16h) ──► Phase 3 (降级,8.5h)
                                               │
                                               └──► Phase 4a (迁PG,5h) ──► Phase 4b (pgvector,6h)  [并行接 Phase 2]
                                               
                                               Phase 5 (可靠性,4h) [可与 Phase 2 并行]

Phase 6 (真实微信支付,≥1周)  [MVP 之后独立里程碑，review I2]
```

## 周级排期（v2.1）

| 周 | 任务 | 工时 | 产出 |
|----|------|------|------|
| W2 | Phase 0 安全加固 | 5h | 强制认证 · Dev Mode 收紧 · WS token · 限流接入 · 路径清理 |
| W3 上 | Phase 1 状态外置（1.1+1.2+1.3） | 6.5h | _load_sessions 启动加载 · Orchestrator 迁 Redis · main.py 接入 |
| W3 下 | Phase 4a + 4b（持久层迁 PG + pgvector） | 11h | 向量与业务合一（SQLite→PG 全量迁移） |
| W4 上 | Phase 1 收尾（1.4+1.5）+ Phase 5 | 7h | 限流迁 Redis · print 清理 · 同步调用修复 · LLM 重试 |
| W4 下 | Phase 2.1-2.3 billing 框架 | 5.5h | entitlement + quota + __init__ |
| W5 上 | Phase 2.4-2.6 MeteredLLMClient | 5.5h | 计量闸门就位 |
| W5 下 | Phase 2.7-2.9 集成 + API + 降级接入 | 5h | 计费链路完整（含手动激活） |
| W6 上 | Phase 3.1-3.3 RuleEvaluator + 题库 | 5.5h | 免费版零 LLM |
| W6 下 | Phase 3.4-3.6 集成 + 抽检 | 3h | 降级引擎上线 |

**累计 ~54h ≈ 6-7 周（8-10h/周）**
> 注：W3 下为 11h 重周，若单周 <10h 可顺延至 W4 初；Phase 6 不计入 MVP 周期。

---

## 改造后状态预估（v2.1）

| 维度 | v1 审计 | v2 审计 | 改造后(MVP) | 生产级线 |
|------|--------|--------|------------|---------|
| 安全性 | 25% | 25% | **85%** | 80% ✅ |
| 可靠性 | 40% | 50% | **80%** | 80% ✅ |
| 可扩展性 | 15% | 30% | **80%** | 80% ✅ |
| 可观测性 | 45% | 50% | **60%** | 80% ⚠️ |
| 计费能力 | 0% | 0% | **60%** | 80% ⚠️（手动激活，真实支付见 Phase 6） |
| 降级能力 | 20% | 25% | **80%** | 80% ✅ |
| **整体** | **~24%** | **~30%** | **~74%** | **80%** |

> v2 审计时因 History 迁 PG + evaluator 异步化 + 共享线程池 + ASR 模块等改进，整体就绪度从 ~24% 提升到 ~30%。改造后（含 v2.1 修正）达 ~74%，安全性/可靠性/可扩展性/降级能力达生产级线；计费能力因真实支付延后为 60%（手动激活可用），可观测性 60% 为已知短板。Phase 6 完成后计费能力补满。
