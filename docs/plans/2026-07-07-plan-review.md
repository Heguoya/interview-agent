# 生产级改造方案 v2 — Code Review

> 审查对象：`docs/plans/2026-07-08-production-hardening-plan.md`（v2）
> 审查方式：逐条核对方案中引用的行号 / 函数 / 代码片段 vs 实际源码（已读 `interview.py` / `deps.py` / `auth.py` / `rate_limiter.py` / `local_openai.py` / `index_builder.py` / `orchestrator.py` / `follow_up.py` / `summarizer.py` / `deepseek.py` / `db/models.py` / `db/database.py`，并对关键符号做全仓 grep）
> 结论：**方案方向正确、阶段划分合理、可达标**，但存在 **2 处照做即报错的 Critical 缺陷**、**2 处范围低估的 Important 风险**、若干 Minor 一致性问题。建议先修 plan 再开工 Phase 0。

---

## 一、逐条核验（方案 claim vs 实际代码）

| # | 方案 claim | 位置 | 核验结果 |
|---|-----------|------|---------|
| 0.1 | `submit_answer`/`get_summary`/`get_state` 无认证 | `interview.py:86-118` | ✅ 三函数均无 `get_current_user` 调用，确认 |
| 0.2 | Dev Mode 全局放行 | `deps.py:14` | ✅ `DEV_MODE = not os.getenv("WX_APPID") and not os.getenv("SMS_PROVIDER")`，确认 |
| 0.3 | WebSocket 无 token 校验 | `interview.py:136` | ✅ `ws_interview` 直接 `ws_manager.connect` 无校验，确认 |
| 0.4 | SMS dev mode 接受任意 6 位码 | `auth.py:237-256` | ✅ 无 provider 分支仅 `logger.info`，接受任意码，确认 |
| 0.5 | 硬编码 URL / 路径漂移 | `local_openai.py:143` · `index_builder.py:119` | ✅ 默认值分别为 `192.168.1.21:9999/v1` 与 `D:/Evan/...`，确认（但 docstring 也有，见 Minor#5） |
| 0.6 | 限流器定义了但无路由引用 | `rate_limiter.py` 全仓 | ✅ grep 仅定义处出现，零 `Depends()` 引用，确认 |
| 1.1 | `_load_sessions_cache` 定义了但从未调用 | `auth.py:53-81` | ✅ grep 仅定义 + docstring 提及，从未调用，确认 |
| 1.2 | Orchestrator 运行时状态纯内存 | `orchestrator.py:31` | ✅ `self._sessions: Dict[...] = {}`，确认 |
| 3.2 | `follow_up` 内联规则降级 | `follow_up.py:58-63` | ✅ `_rule_follow_up` 内联，确认 |
| 5.1 | `follow_up`/`summarizer` 同步调 `invoke` | `follow_up.py:48` · `summarizer.py:119` | ✅ 均有 `self.llm.invoke(...)`，确认 |
| 5.2 | DeepSeek 无重试 | `deepseek.py:60-73` | ✅ 仅 try/except 返回 `""`，确认 |

**11 项关键 claim 全部与实际代码一致** —— 方案的事实基础扎实，v2 审计可信。

---

## 二、Critical（照做会报错，必须修）

### C1 — Phase 1.1 的 async `validate_token` 引用了不存在的 `record.data`

方案 Phase 1.1 的 DB fallback 代码：

```python
record = result.scalar_one_or_none()
if record:
    session = json.loads(record.data)   # ← Session 模型没有 data 列
    _sessions_cache[token] = session
    return session
```

实际 `db/models.py:26-37` 的 `Session` 模型只有**独立列**（`token/user_id/auth_type/phone/openid/created_at/last_active`），**没有 `data` JSON 列**。`record.data` 会直接 `AttributeError`。

**正确写法**（复用 `_load_sessions_cache` 在 70-77 行已有的重建模式）：

```python
async def validate_token(token: str) -> Optional[dict]:
    session = _sessions_cache.get(token)
    if session and time.time() - session.get("last_active", 0) < _session_ttl:
        session["last_active"] = time.time()
        return session
    try:
        from db.database import _SessionLocal
        from db.models import Session as SessionModel
        from sqlalchemy import select
        from datetime import timedelta
        if _SessionLocal is None:
            return None
        async with _SessionLocal() as db:
            result = await db.execute(select(SessionModel).where(
                SessionModel.token == token,
                SessionModel.last_active > datetime.utcnow() - timedelta(seconds=_session_ttl),
            ))
            record = result.scalar_one_or_none()
            if record:
                session = {
                    "user_id": record.user_id,
                    "auth_type": record.auth_type,
                    "phone": record.phone or "",
                    "openid": record.openid or "",
                    "created_at": record.created_at.timestamp() if record.created_at else time.time(),
                    "last_active": record.last_active.timestamp() if record.last_active else time.time(),
                }
                _sessions_cache[token] = session
                return session
    except Exception as e:
        logger.warning("[auth] validate_token DB fallback failed: %s", e)
    return None
```

### C2 — 把 `validate_token` 改 async 后，方案只标注了 `deps.py` 一处调用点

方案在 1.1 末尾注明「`deps.py` 调用处加 `await`」，但**整个仓还有两处同步调用未标注**，改 async 后会静默返回协程（后续 `.get()` 直接 `AttributeError`）：

| 调用点 | 当前代码 | 需改为 |
|--------|---------|--------|
| `api/deps.py:36` | `session = validate_token(token)` | `session = await validate_token(token)`（方案已标注 ✅） |
| `api/interview.py` ws_interview（方案 0.3 行 113） | `session = validate_token(token)` | `session = await validate_token(token)` ❗方案漏标 |
| `api/auth.py:278` `refresh_session` | `session = validate_token(token)` | `session = await validate_token(token)` ❗方案漏标 |

> **设计建议**：Phase 1.1 本质是「重启后已登录用户的 token 仍有效」。更简单的做法是**只在 `main.py` lifespan 调用一次 `_load_sessions_cache()`**（方案自己列出的备选方案），`validate_token` 保持 sync、零 ripple。Redis 在 1.2-1.3 也会接入，可后续把活跃 token 镜像到 Redis。建议方案**改回「启动加载」这一更轻的路线**，避免三处调用点重构风险。

---

## 三、Important（范围低估 / 策略风险）

### I1 — Phase 4「pgvector 迁移」实为「SQLite → PostgreSQL 全量迁移」，6h 严重低估

当前持久层是 **SQLite**（`db/database.py:21` 默认 `sqlite+aiosqlite:///./data/interview_history.db`）。pgvector **只能跑在 PostgreSQL 里**，所以 Phase 4 不是「换一个向量库」，而是把 `auth_sessions` / `interview_sessions` / `question_records` / `users` 全部从 SQLite 迁到 PostgreSQL，工作量为：

- 起一个真实 Postgres 实例 + `CREATE EXTENSION vector`
- `DB_PATH` 切到 `postgresql+asyncpg://`（ORM 层已 async 兼容，这步小）
- 新增 pgvector 列类型（Phase 4.3 的 `PgVectorStore`）
- **数据迁移脚本**（现有业务数据从 SQLite 倒出再入 PG，含 JSON 列 / datetime 时区差异）
- 在 Postgres 上回归所有 ORM 查询（JSON 列、布尔、自增主键等行为差异）

方案把 W3下产出写成「向量与业务合一」，说明作者意图是迁 PG，但只给 6h 且未单独列「SQLite→PG 迁移」条目。**建议**：把 Phase 4 拆成 4a（PG 实例+扩展+URL 切换，2h）和 4b（业务表迁移+回归，另估 4-6h），或显式把「全仓持久层迁 PG」列为独立阶段并重新排期。

### I2 — Phase 2.8 微信支付集成 4h 严重不足，是上线最高外部风险

`api/billing.py` 方案给 4h 含 `plans / create_order / wx_callback`。真实微信支付 **v3** 需要：APIv3 密钥、平台证书下载与轮换、回调签名验签、订单幂等、退款与对账。这是整个 MVP 里**最依赖外部、最易踩坑**的环节，4h 只够写出骨架。

**建议二选一**：
- (a) 给真实支付单独排期（≥ 1 周）并放到 Phase 3 之后；
- (b) Phase 1 MVP 先用「手动激活 / 测试模式」上线（后端生成会员记录 + 人工开通），真实微信支付作为 Phase 4+ 的独立里程碑。对「先验证付费意愿再接支付」的产品节奏也更合理。

---

## 四、Minor（一致性 / 整洁度）

- **M5**：Phase 0.5 的验收 `grep -rn "192.168\|D:/Evan" backend/ --include="*.py"` 会**失败**——`local_openai.py:9` docstring 含 `192.168.1.21`，`index_builder.py:5-7` docstring 含 `D:/Evan`。要么一并清 docstring，要么把 grep 收窄到赋值语句。
- **M6**：Phase 0.6 的 `_: bool = Depends(rate_limit_api)` 类型标注错位——函数返回 `None` 或抛异常，不是 `bool`。FastAPI 不校验 Depends 返回值类型，运行时不崩，但标注误导。建议 `_: None` 或直接 `Depends(rate_limit_api)` 不赋值。
- **M7**：Phase 1.4 的 `RedisRateLimiter` 片段没展示 `rate_limit_api`/`rate_limit_auth` 如何拿到 `redis_client`。它们签名是 `(request: Request)`，应改为 `request.app.state.services.get("redis")`。方案此处偏口头，落地时需补。
- **M8**：Phase 5.1 的 `loop.run_in_executor(None, lambda: self.llm.invoke(...))` 中，`local_openai.invoke()` 内部会 `asyncio.get_event_loop()`（工作线程无运行 loop）→ 可能 `RuntimeError`。由于 `generate()` 已是 async 且优先命中，多数情况无事，但 invoke 兜底路径脆弱。建议统一走客户端 async 接口，或 `asyncio.to_thread(self.llm._sync_call, ...)`。
- **M9**：周级排期与阶段总工时对不齐——阶段合计 51.5h，但 W2–W6 明细加总约 47h（W4 上写 5h，实际 Phase 1 收尾 3h + Phase 5 共 4h = 7h）。「≈6.5 周」应读作 5–6.5 周，建议把排期补齐或注明含 buffer。
- **M10**：存在两个 `init_db`——`db/models.py:74`（sync，返回 sessionmaker）与 `db/database.py:24`（async）。sync 版疑似死代码，可清理（方案未覆盖）。

---

## 五、审查结论与建议

| 维度 | 评价 |
|------|------|
| 事实准确性 | ✅ 11 项关键 claim 与实际代码一致，审计可信 |
| 阶段划分 | ✅ 安全→状态外置→计费→降级→pgvector→可靠性，依赖顺序合理 |
| 代码可落地性 | ⚠️ C1/C2 两处照做即报错，须先修 |
| 范围估算 | ⚠️ I1（PG 迁移）、I2（微信支付）明显低估 |
| 是否可开工 | **建议：先修 C1/C2 + 重排 I1/I2，再开工 Phase 0** |

**下一步建议（任选）**：
1. 我直接把 C1/C2 的修正写回 `2026-07-08-production-hardening-plan.md`（含改用「启动加载」轻量路线）；
2. 重估 I1（SQLite→PG 独立阶段）与 I2（支付延后 / 加预算），更新排期表；
3. 修完即开工 Phase 0 安全加固（5h，纯增量、无破坏性）。
