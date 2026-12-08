# 微信支付 V3 商户配置指南

按顺序完成以下步骤即可启用真实支付。

## 前置条件

- ✅ 已注册**微信支付（商户平台）** — https://pay.weixin.qq.com
- ✅ 已注册**微信公众号（服务号）** — https://mp.weixin.qq.com
- ✅ 已完成**服务号与商户号绑定**（商户平台 → 产品中心 → JSAPI 支付 → 关联 AppID）

## 步骤一：配置商户环境变量

打开 `backend/.env`，填入以下 5 个必填字段：

| 字段 | 获取位置 | 示例 |
| --- | --- | --- |
| `WXPAY_MCHID` | 商户平台 → 账户中心 → 商户信息 → 微信支付商户号 | `1230000109` |
| `WXPAY_APPID` | 公众号平台 → 开发 → 开发管理 → 开发设置 → AppID | `wx1234567890abcdef` |
| `WXPAY_API_V3_KEY` | 商户平台 → 账户中心 → API 安全 → APIv3 密钥 | 32 位随机字符串 |
| `WXPAY_SERIAL_NO` | 商户平台 → 账户中心 → API 安全 → 证书管理 → 证书序列号 | `1234567890ABCDEF` |
| `WXPAY_PRIVATE_KEY` | 商户证书 `apiclient_key.pem` 文件内容（单行，换行用 `\n`） | `-----BEGIN PRIVATE KEY-----\nMIIE...` |

**关于 `WXPAY_PRIVATE_KEY`：** 这是从微信支付平台下载的 `apiclient_key.pem` 文件内容。  
在 `.env` 中需要用 `\n` 代替真实换行，写成一行：

```
WXPAY_PRIVATE_KEY=-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQ...
```

## 步骤二：配置回调地址

设置 `WXPAY_NOTIFY_URL`：

- 生产环境：`https://your-domain.com/api/billing/wxpay/notify`
- 本地开发：使用内网穿透（如 [ngrok](https://ngrok.com)）暴露本地 8000 端口

验证：配置完成后启动后端，日志中能看到 `[billing] WeChat Pay enabled=True`。

## 步骤三：配置平台证书（可选但建议）

微信支付回调时会用平台证书签名通知。  
从 [微信支付平台证书下载](https://api.mch.weixin.qq.com/v3/certificates) 获取或使用下载工具。

下载后将证书公钥赋值给：

```
WXPAY_PLATFORM_PUBLIC_KEY=-----BEGIN CERTIFICATE-----\nMIIEQzCCAyugAwIBAg...
```

> 不配置时回调跳过验签（开发可用），生产建议配置。

## 步骤四：验证

启动后端，执行以下测试：

```bash
# 1. 终端查看配置是否生效
grep -n 'WXPAY' backend/.env

# 2. 启动后端
cd backend && uvincorn main:app --reload

# 3. 检查日志是否有 WeChat Pay enabled=True
# 4. 执行单测
python -m pytest tests/test_wxpay.py -v
```

预期输出：`12 passed`（所有 WeChat Pay V3 密码学功能测试通过）。

## 流程回顾

```
用户点击「购买」
  → POST /api/billing/create_order { plan_id }
  → 后端调用微信 V3 API 下单：POST /v3/pay/transactions/jsapi
  → 返回 { pay: { appId, timeStamp, nonceStr, package: "prepay_id=wx...", signType, paySign } }
  → 前端（Web H5 / 小程序）调起支付组件：
      - Web/公众号: wx.chooseWXPayment(pay)
      - 小程序: uni.requestPayment(pay)
  → 微信支付页弹出 → 用户支付 → 微信异步通知 WXPAY_NOTIFY_URL
  → 后端验签 → 解密 resource → 更新订单状态 → grant_membership()
  → 前端轮询 /api/billing/orders/{id} 或收到 WebSocket 通知
```

## 常见问题

**Q: 下单返回 502 错误？**  
A: 检查 `WXPAY_PRIVATE_KEY` 格式是否正确（换行符 `\n`）、`WXPAY_SERIAL_NO` 是否与证书匹配。

**Q: 回调收不到通知？**  
A: 确认 `WXPAY_NOTIFY_URL` 是公网可访问地址（微信不会回调内网 IP）。

**Q: 配置了所有字段但仍然是 mock 支付？**  
A: 检查字段名拼写，config.py 的 `from_env()` 中 `enabled = all([mchid, appid, api_v3_key, serial_no, private_key])` 多一个空格都会导致 `enabled=False`。
