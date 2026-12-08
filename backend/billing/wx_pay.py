"""
微信支付 V3 (JSAPI) 客户端。

实现规范要求的四块能力：
  1. 请求签名   —— 商户私钥 RSA-SHA256，生成 ``Authorization`` 头
  2. JSAPI 下单 —— POST /v3/pay/transactions/jsapi，返回 prepay_id + 前端调起支付参数
  3. 回调验签   —— 用微信平台证书公钥验 ``Wechatpay-Signature``
  4. 回调解密   —— AES-256-GCM（APIv3 密钥）解密 ``resource.ciphertext``

所有密码学函数都是纯函数，无网络依赖即可单测（见 tests/test_wxpay.py）。
真实联调需要商户号/证书/私钥，缺省时上层走 mock 下单（见 api/billing.py）。
"""

import base64
import json
import time
import uuid

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

WECHAT_API_BASE = "https://api.mch.weixin.qq.com"


class WeChatPayError(Exception):
    """微信支付接口或配置错误。"""


class WeChatPayV3:
    """微信支付 V3 JSAPI 客户端。"""

    def __init__(
        self,
        mchid: str,
        appid: str,
        api_v3_key: str,
        serial_no: str,
        private_key_pem: str,
        notify_url: str = "",
    ):
        self.mchid = mchid
        self.appid = appid
        self.api_v3_key = api_v3_key
        self.serial_no = serial_no
        self.notify_url = notify_url
        if isinstance(private_key_pem, str):
            private_key_pem = private_key_pem.encode("utf-8")
        self._private_key = serialization.load_pem_private_key(
            private_key_pem, password=None
        )
        if not isinstance(self._private_key, rsa.RSAPrivateKey):
            raise WeChatPayError("private_key 必须是 RSA 私钥 PEM")

    # ── 签名 ──
    def _sign(self, message: str) -> str:
        sig = self._private_key.sign(
            message.encode("utf-8"), padding.PKCS1v15(), hashes.SHA256()
        )
        return base64.b64encode(sig).decode("ascii")

    def build_authorization(self, method: str, url_path: str, body: str = ""):
        """构造微信支付请求头 ``Authorization`` 及用于日志的 ts/nonce。"""
        ts = str(int(time.time()))
        nonce = uuid.uuid4().hex
        message = f"{method}\n{url_path}\n{ts}\n{nonce}\n{body}\n"
        signature = self._sign(message)
        auth = (
            f'WECHATPAY2-SHA256-RSA2048 mchid="{self.mchid}",'
            f'nonce_str="{nonce}",signature="{signature}",'
            f'timestamp="{ts}",serial_no="{self.serial_no}"'
        )
        return auth, ts, nonce

    # ── 下单 ──
    def create_jsapi_order(
        self, out_trade_no: str, description: str, amount_cents: int, openid: str
    ) -> dict:
        """统一下单（JSAPI），返回前端 ``wx.requestPayment`` 所需的全部参数。"""
        url_path = "/v3/pay/transactions/jsapi"
        body = json.dumps(
            {
                "mchid": self.mchid,
                "appid": self.appid,
                "description": description,
                "out_trade_no": out_trade_no,
                "notify_url": self.notify_url,
                "amount": {"total": amount_cents, "currency": "CNY"},
                "payer": {"openid": openid},
            },
            ensure_ascii=False,
        )
        auth, _ts, _nonce = self.build_authorization("POST", url_path, body)
        resp = requests.post(
            WECHAT_API_BASE + url_path,
            data=body.encode("utf-8"),
            headers={
                "Authorization": auth,
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "interview-agent/1.0",
            },
            timeout=10,
        )
        if resp.status_code != 200:
            raise WeChatPayError(
                f"create_order HTTP {resp.status_code}: {resp.text}"
            )
        prepay_id = resp.json().get("prepay_id")
        if not prepay_id:
            raise WeChatPayError(f"create_order 缺少 prepay_id: {resp.text}")
        return self.build_jsapi_pay_params(prepay_id)

    def build_jsapi_pay_params(self, prepay_id: str) -> dict:
        """由 prepay_id 构造前端 JSAPI 调起支付参数（paySign）。"""
        ts = str(int(time.time()))
        nonce = uuid.uuid4().hex
        package = f"prepay_id={prepay_id}"
        message = f"{self.appid}\n{ts}\n{nonce}\n{package}\n"
        pay_sign = self._sign(message)
        return {
            "appId": self.appid,
            "timeStamp": ts,
            "nonceStr": nonce,
            "package": package,
            "signType": "RSA",
            "paySign": pay_sign,
            "prepay_id": prepay_id,
        }

    # ── 回调验签 / 解密（静态方法，便于脱离实例单测） ──
    @staticmethod
    def verify_signature(
        platform_public_key_pem: str,
        timestamp: str,
        nonce: str,
        body: str,
        signature_b64: str,
    ) -> bool:
        """验证微信回调签名。message = '{timestamp}\n{nonce}\n{body}\n'。"""
        pub = serialization.load_pem_public_key(
            platform_public_key_pem.encode("utf-8")
            if isinstance(platform_public_key_pem, str)
            else platform_public_key_pem
        )
        message = f"{timestamp}\n{nonce}\n{body}\n".encode("utf-8")
        try:
            pub.verify(
                base64.b64decode(signature_b64),
                message,
                padding.PKCS1v15(),
                hashes.SHA256(),
            )
            return True
        except Exception:
            return False

    @staticmethod
    def decrypt_resource(api_v3_key: str, resource: dict) -> dict:
        """AES-256-GCM 解密回调 ``resource``，返回明文 JSON dict。"""
        key = api_v3_key.encode("utf-8") if isinstance(api_v3_key, str) else api_v3_key
        nonce = resource["nonce"].encode("utf-8")
        ciphertext = base64.b64decode(resource["ciphertext"])
        aad = resource.get("associated_data") or ""
        aad = aad.encode("utf-8") if aad else b""
        plaintext = AESGCM(key).decrypt(nonce, ciphertext, aad)
        return json.loads(plaintext.decode("utf-8"))
