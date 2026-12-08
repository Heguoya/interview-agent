# AI面试教练 — 部署文档

## 目录

1. [项目架构](#1-项目架构)
2. [后端部署 (Docker)](#2-后端部署-docker)
3. [知识库向量化](#3-知识库向量化)
4. [微信小程序发布](#4-微信小程序发布)
5. [H5 网页版部署](#5-h5-网页版部署)
6. [App 云打包 (iOS/Android)](#6-app-云打包-iosandroid)
7. [环境变量说明](#7-环境变量说明)
8. [微信支付 V3 配置](#8-微信支付-v3-配置)
9. [常见问题](#9-常见问题)

---

## 1. 项目架构

```
interview-web/
├── backend/           # Python FastAPI 后端
│   ├── main.py        # 入口 (uvicorn)
│   ├── agent/         # Interview Agent (RAG + LLM)
│   ├── api/           # REST + WebSocket + Auth
│   ├── rag/           # 向量检索管道
│   ├── llm/           # LLM 客户端 (DeepSeek/Ollama/Local)
│   ├── voice/         # TTS + ASR
│   └── db/            # SQLAlchemy ORM
├── frontend/          # Web 前端 (Vue 3 + Vite, PC 端)
├── miniapp/           # uni-app 多端 (微信小程序/H5/App)
│   └── src/
│       ├── pages/     # 7 个页面 (login/index/interview/result/history/knowledge)
│       ├── api/       # HTTP 请求封装
│       └── stores/    # Pinia 状态管理
├── nginx/             # Nginx 反向代理配置
├── docker-compose.yml # Docker 编排
└── docs/              # 文档
```

**多端关系：**

```
┌─────────────┐   ┌──────────────┐   ┌──────────────┐
│  微信小程序   │   │  H5 网页版    │   │  App (iOS/安卓) │
│  uni-app     │   │  uni-app     │   │  uni-app       │
│  mp-weixin   │   │  h5 build    │   │  app-plus build│
└──────┬──────┘   └──────┬───────┘   └──────┬────────┘
       │                 │                   │
       └────────────┬────┴───────────────────┘
                    │  HTTP / WebSocket
              ┌─────┴─────┐
              │  Nginx     │  反向代理 + WebSocket
              └─────┬─────┘
                    │
              ┌─────┴─────┐
              │  FastAPI   │  后端 + RAG + LLM
              │  :8000     │
              └─────┬─────┘
                    │
         ┌──────────┼──────────┐
         │          │          │
      ChromaDB   DeepSeek   SQLite
      (向量库)   (LLM)    (历史记录)
```

---

## 2. 后端部署 (Docker)

### 2.1 前置条件

- Docker + Docker Compose 已安装
- 一台云服务器（阿里云/腾讯云等），推荐 2核4G 以上（RAG 向量检索需要内存）
- 已注册 DeepSeek 账号并获取 API Key

### 2.2 配置环境变量

```bash
cd interview-web

# 复制环境变量模板
cp .env.docker .env

# 编辑配置（必填项）
vi .env
```

**必须修改的配置：**

```bash
# LLM — 填入你的 DeepSeek API Key
DEEPSEEK_API_KEY=sk-your-actual-key

# CORS — 改为你的域名
CORS_ALLOW_ORIGINS=https://your-domain.com

# 微信小程序（如需微信登录）
WX_APPID=wx1234567890
WX_SECRET=your-wx-secret

# 微信支付 V3（可选；所有字段留空则自动 mock）
# 详见 docs/WECHAT_PAY_SETUP.md
# WXPAY_MCHID=
# WXPAY_APPID=
# WXPAY_API_V3_KEY=
# WXPAY_SERIAL_NO=
# WXPAY_PRIVATE_KEY=
# WXPAY_NOTIFY_URL=
```

### 2.3 启动服务

```bash
# 构建并启动
docker compose up -d --build

# 查看日志
docker compose logs -f backend

# 检查健康状态
curl http://localhost/health
```

### 2.4 验证部署

```bash
# 健康检查
curl http://localhost/health
# 期望返回: {"status":"ok","retriever":true,"orchestrator":true}

# API 信息
curl http://localhost/
```

### 2.5 常用运维命令

```bash
# 停止
docker compose down

# 重启
docker compose restart

# 查看后端日志
docker compose logs -f backend

# 进入后端容器
docker compose exec backend bash

# 重建（代码更新后）
docker compose up -d --build backend
```

---

## 3. 知识库向量化

后端需要将面试知识 Markdown 文件向量化后才能进行 RAG 检索。

### 3.1 本地向量化

```bash
cd backend
python -m rag.index_builder --repo /path/to/your/interview/notes
```

### 3.2 Docker 环境向量化

```bash
# 进入容器执行
docker compose exec backend python -m rag.index_builder --repo /app/knowledge
```

向量化完成后，数据保存在 `chroma_db/` 目录（Docker 环境中是持久化 Volume）。

---

## 4. 微信小程序发布

### 4.1 注册小程序

1. 访问 [mp.weixin.qq.com](https://mp.weixin.qq.com) 注册小程序账号
2. 获取 **AppID**
3. 在「开发管理」→「服务器域名」中添加：
   - request 合法域名：`https://your-domain.com`
   - socket 合法域名：`wss://your-domain.com`

### 4.2 配置 AppID

编辑 `miniapp/src/manifest.json`，填入你的 AppID：

```json
{
  "mp-weixin": {
    "appid": "wx1234567890abcdef",
    "setting": {
      "urlCheck": true
    }
  }
}
```

### 4.3 构建

```bash
cd miniapp

# 安装依赖
npm install

# 构建微信小程序
npm run build:mp-weixin
```

构建产物在 `miniapp/dist/build/mp-weixin/`

### 4.4 上传发布

1. 下载 [微信开发者工具](https://developers.weixin.qq.com/miniprogram/dev/devtools/download.html)
2. 导入项目，选择 `miniapp/dist/build/mp-weixin/` 目录
3. 填入 AppID
4. 点击「上传」→ 登录微信公众平台 → 提交审核 → 发布

### 4.5 配置生产环境 API 地址

```bash
# 编辑 miniapp/.env.production
VITE_API_BASE=https://your-domain.com
```

构建时使用生产配置：

```bash
npm run build:mp-weixin  # 自动读取 .env.production
```

---

## 5. H5 网页版部署

### 5.1 构建 H5

```bash
cd miniapp

# 安装依赖
npm install

# 构建生产 H5
npm run build:h5
```

构建产物在 `miniapp/dist/build/h5/`

### 5.2 部署到 Nginx

方式一：直接用项目的 nginx 容器

```bash
# 1. 先构建 H5
cd miniapp && npm run build:h5

# 2. 取消 docker-compose.yml 中 H5 静态文件的注释
#    修改 nginx/nginx.conf，取消 location /h5/ 的注释

# 3. 重启 nginx
docker compose restart nginx
```

方式二：独立 Nginx 服务器

```nginx
server {
    listen 80;
    server_name h5.your-domain.com;
    root /path/to/miniapp/dist/build/h5;
    index index.html;

    # SPA 路由
    location / {
        try_files $uri $uri/ /index.html;
    }

    # API 代理
    location /api/ {
        proxy_pass https://your-domain.com;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

### 5.3 本地开发 H5

```bash
cd miniapp
npm run dev:h5
# 访问 http://localhost:8080
```

H5 开发模式下，`manifest.json` 中配置的 devServer proxy 会自动将 `/api` 请求代理到后端。

### 5.4 H5 特殊说明

- **语音识别**：H5 环境使用浏览器原生 Web Speech API（需要 Chrome/Edge），无需后端 ASR
- **路由模式**：使用 Hash 路由（`#/pages/index/index`），无需服务器端配置
- **兼容性**：推荐 Chrome 80+、Safari 14+、微信内置浏览器

---

## 6. App 云打包 (iOS/Android)

### 6.1 准备工作

1. 下载 [HBuilderX](https://www.dcloud.io/hbuilderx.html)（标准版即可）
2. 用 HBuilderX 打开 `miniapp/` 目录
3. 确保已在 `manifest.json` 中配置好 app 信息

### 6.2 manifest.json App 配置

已在 `miniapp/src/manifest.json` 的 `app-plus` 段配置：

```json
{
  "app-plus": {
    "distribute": {
      "android": {
        "permissions": [
          "RECORD_AUDIO",      // 语音录制
          "INTERNET",           // 网络
          "ACCESS_NETWORK_STATE",
          "ACCESS_WIFI_STATE"
        ]
      },
      "ios": {}
    }
  }
}
```

### 6.3 云打包步骤

1. HBuilderX 中：**发行** → **原生App-云打包**
2. 选择平台（Android / iOS）
3. 填写应用名称、版本号
4. **Android**：
   - 可选择使用公共测试证书，或上传自己的签名证书
   - 打包类型选择「正式版」
5. **iOS**：
   - 需要提供 Apple Developer 账号
   - 需要上传 iOS 证书和描述文件（通过 HBuilderX 或苹果开发者后台）
6. 点击「打包」，等待云端完成（通常 5-15 分钟）
7. 下载 APK/IPA 安装包

### 6.4 本地测试（Android）

```bash
cd miniapp

# 构建 App
npm run build:app-android

# 或使用自定义基座（调试模式）
npm run build:app-android -- --custom
```

### 6.5 注意事项

- **录音权限**：Android 需要在 manifest.json 中声明 `RECORD_AUDIO` 权限（已配置）
- **iOS 隐私描述**：需要在 `Info.plist` 中添加 `NSMicrophoneUsageDescription`（通过 HBuilderX manifest 可视化配置）
- **HTTPS**：App 打包发布后，后端必须使用 HTTPS（微信小程序同理）

---

## 7. 环境变量说明

| 变量名 | 必填 | 默认值 | 说明 |
|--------|------|--------|------|
| `DEEPSEEK_API_KEY` | ✅ | `""` | DeepSeek API 密钥 |
| `DEEPSEEK_MODEL` | | `deepseek-chat` | LLM 模型名 |
| `LLM_PROVIDER` | | `deepseek` | LLM 提供商：deepseek/ollama/local |
| `EMBEDDING_MODEL` | | `BAAI/bge-small-zh-v1.5` | 嵌入模型 |
| `VECTOR_BACKEND` | | `pgvector` | 向量存储：pgvector（生产，与 PG 合一）/ chromadb（兼容） |
| `REPO_ROOT` | | `/app/knowledge` | 知识库 Markdown 根目录 |
| `APP_PORT` | | `8000` | 后端监听端口 |
| `CORS_ALLOW_ORIGINS` | | `*` | CORS 允许的域名（生产环境必改） |
| `WX_APPID` | | `""` | 微信小程序 AppID |
| `WX_SECRET` | | `""` | 微信小程序 Secret |
| `SMS_PROVIDER` | | `""` | 短信提供商（可选：aliyun） |
| `ALIYUN_SMS_ACCESS_KEY` | | `""` | 阿里云 SMS AccessKey |
| `TTS_PROVIDER` | | `edge-tts` | TTS 提供商 |
| `ASR_PROVIDER` | | `dashscope` | ASR 提供商 |

---

## 8. 常见问题

### Q: Docker 构建很慢？

向量模型（sentence-transformers）首次下载较大（~100MB）。可以：
- 使用 Docker Volume 缓存 `chroma-data`
- 在本地先下载好模型，挂载到容器

### Q: 微信小程序请求失败？

1. 检查 `manifest.json` 中 `urlCheck` 是否为 `false`（开发阶段）
2. 检查后端是否已启动且端口正确
3. 检查 `.env.production` 中 `VITE_API_BASE` 是否正确

### Q: H5 页面空白？

1. 检查是否使用了 `history` 路由模式（应使用 `hash` 模式）
2. 检查 Nginx 是否配置了 `try_files` 回退到 `index.html`

### Q: 语音识别不工作？

- **小程序**：需要配置微信语音识别插件，或使用后端 ASR
- **H5**：需要 Chrome/Edge 浏览器，且页面必须通过 HTTPS 或 localhost 访问
- **App**：已声明录音权限，检查设备设置中是否授予了录音权限

### Q: App 云打包失败？

- iOS 需要 Apple Developer 付费账号（$99/年）
- Android 可使用公共测试证书进行测试
- 检查 HBuilderX 版本是否为最新

## 8. 微信支付 V3 配置

详见独立文档 [`docs/WECHAT_PAY_SETUP.md`](WECHAT_PAY_SETUP.md)。

快速参考：

```bash
# 5 项必填（缺一不可）
WXPAY_MCHID=1230000109          # 商户号
WXPAY_APPID=wx1234567890abc     # 公众号 AppID
WXPAY_API_V3_KEY=xxxxxxxxxxxx   # APIv3 密钥
WXPAY_SERIAL_NO=ABCDEF123456    # 商户证书序列号
WXPAY_PRIVATE_KEY="-----BEGIN PRIVATE KEY-----\nMIIEv..."  # 私钥（单行）

# 1 项可选但建议配置
WXPAY_NOTIFY_URL=https://your-domain.com/api/billing/wxpay/notify

# 1 项生产建议（平台证书验签）
# WXPAY_PLATFORM_PUBLIC_KEY=

# 全部填对 → 自动启用真实 JSAPI 支付（无需改代码）
# 全部留空 → 自动降级 mock 模式（可用 TEST_ACTIVATION_CODE 测试）
```
