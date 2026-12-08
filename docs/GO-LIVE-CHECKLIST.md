# 🚀 上线 Checklist —— 从代码到生产

> **状态**：纯代码交付物已全部就位（v4，10 项 commit）。
> **本文档**：从零到生产环境的逐项操作清单，你按顺序执行即可。

---

## ▸ 第一步：资质（必须先办完，不可并行）

| # | 事项 | 耗时 | 费用 | 说明 |
|---|------|------|------|------|
| 1 | **注册个体工商户** | 1-3 天 | ¥0（代办 ¥500-1000） | 微信支付的硬前提。去当地工商或「一网通办」在线注册。**本周内必须决断** |
| 2 | **申请微信支付商户号** | 1-3 天 | ¥0（通道费 0.6%） | 拿到个体户执照后，微信支付官网申请。审核通过后获取：商户号（mchid）、APIv3 密钥、商户 API 证书 |
| 3 | **注册微信小程序** | 即时 | ¥0 | 微信公众平台注册，获取 AppID。用于小程序真机调试 |
| 4 | **ICP 备案** | ≈20 天 | ¥0 | 域名实名 → 备案系统提交 → 管局审核。备案期间可并行做其他工作 |

**要点**：
- 步骤 1-3 无严格先后顺序，但**微信支付商户号必须等个体户执照**才能申请。
- 步骤 4（ICP 备案）可以在步骤 1-3 进行中同步提交，唯一依赖是已有域名。

---

## ▸ 第二步：配置环境变量

先拿到商户号后，在 `.env` 或服务器环境变量中设置以下内容。

### 数据库（本地已配置）

```bash
DB_PATH=postgresql+asyncpg://postgres:密码@localhost:5432/postgres
POSTGRES_PASSWORD=你的密码
```

### Redis（部署时容器化，无需单独配置）

```bash
REDIS_URL=redis://redis:6379/0    # Docker Compose 内部网络；本地开发用 redis://localhost:6379/0
```

### 微信支付（真实上线时必须全部配齐）

```bash
# 商户号基本信息
WXPAY_MCHID=16xxxxxxxxx          # 微信支付商户号（微信支付平台获取）
WXPAY_APPID=wx0xxxxxxxxxxxxx     # 公众号/小程序的 AppID
WXPAY_API_V3_KEY=一串32字节密钥   # APIv3 密钥（自己设置，32 位 hex/ascii）
WXPAY_SERIAL_NO=0xABCD1234...     # 商户 API 证书序列号（证书详情页查看）
WXPAY_PRIVATE_KEY="-----BEGIN PRIVATE KEY-----\n...\n-----END PRIVATE KEY-----"
                                  # 商户 API 证书私钥 PEM 文件内容
WXPAY_NOTIFY_URL=https://你的域名/api/billing/wxpay/notify
                                  # 支付成功回调地址（必须公网可访问的 HTTPS）

# 微信平台证书（可选但建议）：用于回调验签。
# 首次配置时可通过 WeChatPayV3.download_platform_certs() 下载，或留空让回调跳验签
WXPAY_PLATFORM_PUBLIC_KEY="-----BEGIN PUBLIC KEY-----\n...\n-----END PUBLIC KEY-----"

# 测试激活码（上线后可移除或改为内部白名单）
TEST_ACTIVATION_CODE=test-activate-2026
```

### 开发/调试

```bash
DEV_MODE=true                    # 开启后 wx-login 返回 mock token，所有接口免真实鉴权
                                 # 生产务必设为 false！
```

---

## ▸ 第三步：微信支付联调

代码已就位，只需配置好环境变量即可启用真实支付。

### 验证流程

1. **配置环境变量**（见上一步）
2. **重启后端**，确认日志：
   ```
   [wxpay] WeChat Pay V3 enabled (mchid=16xxxxxxxxx)
   ```
3. **创建订单（JSAPI 下单）**：
   ```bash
   curl -X POST https://你的域名/api/billing/create_order \
     -H "Authorization: Bearer <用户 token>" \
     -H "Content-Type: application/json" \
     -d '{"plan_id":"pro_monthly"}'
   ```
   - 成功：返回包含 `prepay_id` 和 `paySign` 的 JSAPI 调起支付参数
   - 失败：检查日志错误（如签名失败、商户号未授权）

4. **前端调起支付**（在微信浏览器/小程序中）：
   - 公众号 H5：微信 JS-SDK `wx.chooseWXPayment()`
   - 小程序：`wx.requestPayment()`
   - 前端代码已内置两种路径（`components/MembershipPage.vue`）

5. **回调验证**：
   - 支付成功后微信自动 POST 到 `WXPAY_NOTIFY_URL`
   - 回调日志搜索 `[billing] process_paid_notification ok`
   - 自动 `grant_membership()` 写入 Membership 表

### 常见问题

| 问题 | 排查方向 |
|------|---------|
| 统一下单返回 401 | 商户 API 证书序列号不匹配 / 私钥格式错误 / mchid 填错 |
| 前端调不起微信支付 | 未在微信 JSAPI 安全域名配置中 / AppID 与商户号未关联 |
| 回调收不到 | notify_url 必须是 HTTPS 公网可达 / 微信会重试 3 次 |
| 回调返回 500 | 检查回调日志：签名验证失败 / 订单找不到 / 数据库写失败 |

---

## ▸ 第四步：部署到生产

### Docker Compose（推荐方式）

确保部署服务器已安装 Docker + Docker Compose。

1. **克隆代码**：
   ```bash
   git clone https://github.com/你的仓库/interview-web.git
   cd interview-web
   ```

2. **配置环境变量**：
   ```bash
   cp docker-compose.yml docker-compose.prod.yml
   # 编辑 docker-compose.prod.yml 中的 environment 段落，填入真实密钥
   ```

3. **构建并启动**：
   ```bash
   docker compose -f docker-compose.prod.yml up -d --build
   ```

4. **验证**：
   ```bash
   curl http://localhost:8000/health  # 应返回 JSON 状态
   ```

### Nginx 反向代理（前端 + 后端托管）

项目中已有 `nginx/` 目录和 `nginx.conf` 配置，参考 `docs/DEPLOY.md`。

### 关键部署配置

| 配置项 | 推荐值 | 说明 |
|--------|--------|------|
| 后端端口 | 8000 | uvicorn 默认端口，Nginx 反向代理到 80 |
| Redis | Docker 内容器 | `redis-server` 无需持久化（仅缓存） |
| PostgreSQL | Docker 内容器或 RDS | 数据持久化，建议生产用 RDS |
| torch 重装 | 部署时需在 Dockerfile 中固化 | 见下方"生产 torch 固化" |

### 生产 torch 固化

嵌入模型依赖 torch（CPU 版）。部署时 Dockerfile 需加：

```dockerfile
RUN pip install --force-reinstall --no-deps torch --index-url https://download.pytorch.org/whl/cpu
```

否则在 huggingface 被墙或网络受限的环境下，首次加载模型时会崩溃。

---

## ▸ 第五步：上线验证清单

### 🟢 必须通过（阻塞性）

- [ ] `health` 接口返回 OK：
  ```bash
  curl https://你的域名/health
  # 应返回 {"status":"healthy","services":{"db":true,...}}
  ```
- [ ] PostgreSQL 连接正常（日志无 `db FAILED`）
- [ ] Redis 连接正常（日志无 `redis FAILED`）
- [ ] 前端页面可访问（Vue3 构建产物 + Nginx 托管）
- [ ] 后端接口可访问：`GET /api/billing/plans` 返回套餐列表
- [ ] 用户注册/登录：小程序 `wx-login` 或 H5 微信 OAuth2
- [ ] 免费用户可答题：每天 3 题规则评分（不走 LLM）
- [ ] 激活码测试：`POST /api/billing/activate` 使用 `TEST_ACTIVATION_CODE` 激活 pro_monthly
- [ ] 知识库检索：`POST /api/knowledge/search?query=Java GC` 返回命中结果
- [ ] 实时面试 WS：连接 `wss://你的域名/api/ws/interview/{id}?token=xxx` 后收发消息正常

### 🟡 建议验证（非阻塞但重要）

- [ ] 微信支付统一下单成功
- [ ] 支付成功回调正确发放权益
- [ ] 权益过期自动降级为 free
- [ ] 并发面试场景（2-3 人同时答题）
- [ ] CORS 配置正确（非 `*` + `credentials` 组合）
- [ ] HTTPS 证书自动续期（Let's Encrypt + certbot）

### 🔴 上线前必须关掉的

- [ ] 关闭 `DEV_MODE=true`（所有接口将强制鉴权）
- [ ] 移除或限制 `TEST_ACTIVATION_CODE`（防止越权激活会员）
- [ ] 禁止 `CORS_ALLOW_ORIGINS=*`（生产应设为具体域名）

---

## ▸ 第六步：运维备忘录

### 日常监控

| 指标 | 监控方式 |
|------|---------|
| 后端进程存活 | `docker ps` / `systemctl status uvicorn` |
| 健康检查 | 每分钟 `curl /health`，失败告警 |
| 数据库连接池 | PostgreSQL `SELECT count(*) FROM pg_stat_activity` |
| Redis 内存 | `redis-cli info memory` |
| 用户注册量 | `SELECT count(*) FROM users`（每日） |
| 付费转化率 | `SELECT plan_id, count(*) FROM memberships WHERE tier != 'free'` |
| 接口响应时间 | Nginx access log 或 APM（如 SkyWalking） |
| 错误率 | 日志中 `ERROR` 级别条目数 |

### 备份策略

| 数据 | 备份方式 | 频率 |
|------|---------|------|
| PostgreSQL 业务库 | `pg_dump` | 每日 |
| 向量数据 | pg_dump 包含 `knowledge_embeddings` 表 | 每日 |
| 配置文件 | `.env` + `docker-compose.yml` 副本 | 每次修改 |
| Nginx 配置 | 版本控制（git） | 每次修改 |

### 升级流程

1. `git pull` 拉取最新代码
2. 检查 `backend/requirements.txt` 有无新增依赖
3. `docker compose build --no-cache backend`
4. `docker compose up -d`
5. `curl /health` 验证服务正常

---

## ▸ 附：推荐执行顺序（时间线）

```
Week 1 │ 注册个体工商户 ──────► 拿到执照 ──────► 申请微信支付商户号
       │                                          │
Week 2 │ 注册小程序 AppID ◄──── 等待 ICP 备案 ◄── 等待商户号审核
       │                                          │
Week 3 │ 配置环境变量 ────────► 微信支付联调 ◄──── 拿到商户号
       │                                          │
Week 4 │ 部署到服务器 ────────► 上线验证 ────────► 上线
```

> 所有代码都已就位。你只需要跑通以上资质和部署流程，项目就能真正上线收款。
