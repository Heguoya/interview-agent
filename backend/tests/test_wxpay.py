"""
WeChat Pay V3 integration tests (offline).

Two independent layers are covered:

1. Cryptography correctness — the WeChat Pay V3 signature (RSA-SHA256) and
   callback decryption (AES-256-GCM) are round-trip tested with freshly
   generated keys, proving the implementation matches the spec WITHOUT any
   real merchant credentials or network.

2. Entitlement business rules — grant_membership() (credits stacking,
   subscription extension, lifetime, free reset) and process_paid_notification()
   (order -> paid -> membership grant) run against a throwaway SQLite file.

pgvector import is blocked so KnowledgeEmbedding uses the Text fallback on
SQLite (same trick as test_billing.py).
"""

import sys

# Block pgvector BEFORE project imports (see test_billing.py for rationale).
sys.modules["pgvector"] = None

import os
import base64
import json
from datetime import datetime, timedelta
from db.utils import utcnow

_BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

import pytest
from sqlalchemy import delete, select
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import billing.wx_pay as wx
from db.database import init_db, close_db
from db.models import Membership, Order
from billing.entitlement import PLAN_CATALOG
from api.billing import grant_membership, process_paid_notification


# ─────────────────────────────────────────────────────────────
# Crypto helpers
# ─────────────────────────────────────────────────────────────
def _gen_keys():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode("ascii")
    pub_pem = priv.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("ascii")
    return priv_pem, pub_pem


def _rsa_verify_raw(pub_pem: str, message: str, sig_b64: str) -> bool:
    """Standard RSA-SHA256 verify on a full message string."""
    pub = serialization.load_pem_public_key(pub_pem.encode("utf-8"))
    try:
        pub.verify(
            base64.b64decode(sig_b64),
            message.encode("utf-8"),
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
        return True
    except Exception:
        return False


# ─────────────────────────────────────────────────────────────
# Fixtures (throwaway SQLite)
# ─────────────────────────────────────────────────────────────
_DB_FILE = "./_tmp_test_wxpay.db"


@pytest.fixture(scope="session")
async def _wxpay_db():
    if os.path.exists(_DB_FILE):
        os.remove(_DB_FILE)
    await init_db(f"sqlite+aiosqlite:///{_DB_FILE}")
    yield
    await close_db()
    if os.path.exists(_DB_FILE):
        os.remove(_DB_FILE)


@pytest.fixture(autouse=True)
async def _clean(_wxpay_db):
    yield
    from db.database import get_session_local
    factory = get_session_local()
    if factory is None:
        return
    async with factory() as s:
        await s.execute(delete(Order))
        await s.execute(delete(Membership))
        await s.commit()


# ─────────────────────────────────────────────────────────────
# 1) Cryptography
# ─────────────────────────────────────────────────────────────

# ── Merchant signature (for outgoing API calls) ──
# WeChatPayV3._sign / build_authorization: message = METHOD\nURL\nTS\nNONCE\nBODY\n
# Verified manually with same message format (not via verify_signature which
# uses the *callback* message format TS\nNONCE\nBODY\n).

def test_outgoing_sign_roundtrip():
    priv_pem, pub_pem = _gen_keys()
    client = wx.WeChatPayV3("mch", "app", "k" * 32, "serial", priv_pem)

    # build_authorization returns a full Authorization header.
    auth, ts, nonce = client.build_authorization("POST", "/v3/pay/transactions/jsapi", '{"a":1}')
    assert auth.startswith("WECHATPAY2-SHA256-RSA2048")
    assert f'mchid="mch"' in auth
    assert f'serial_no="serial"' in auth
    assert ts.isdigit() and len(nonce) > 0

    # Extract signature and verify against the canonical message format.
    import re
    m = re.search(r'signature="([^"]+)"', auth)
    assert m is not None
    sig_b64 = m.group(1)
    canonical = f"POST\n/v3/pay/transactions/jsapi\n{ts}\n{nonce}\n{{\"a\":1}}\n"
    assert _rsa_verify_raw(pub_pem, canonical, sig_b64)

    # Tampered body must fail.
    assert not _rsa_verify_raw(pub_pem, canonical.replace("a", "b"), sig_b64)


def test_outgoing_sign_nonempty():
    """Sanity: _sign returns a non-empty base64."""
    priv_pem, _ = _gen_keys()
    client = wx.WeChatPayV3("mch", "app", "k" * 32, "serial", priv_pem)
    sig = client._sign("GET\n/v3/x\n0\nx\n\n")
    assert len(sig) > 10
    base64.b64decode(sig)  # must decode cleanly


# ── Callback verification (incoming WeChat platform cert) ──
def test_callback_verify_roundtrip():
    """verify_signature uses the callback message format TS\nNONCE\nBODY\n."""
    _, pub_pem = _gen_keys()
    priv_pem_2, pub_pem_2 = _gen_keys()  # platform cert key pair
    client = wx.WeChatPayV3("plat", "plat", "k" * 32, "serial", priv_pem_2)
    sig = client._sign("123456\na_nonce\ntry body\n")  # message = TS\nNONCE\nBODY\n
    assert wx.WeChatPayV3.verify_signature(pub_pem_2, "123456", "a_nonce", "try body", sig)

    # Tampered body must fail.
    assert not wx.WeChatPayV3.verify_signature(pub_pem_2, "123456", "a_nonce", "TRY BODY", sig)


# ── JSAPI front-end paySign ──
def test_jsapi_paysign_roundtrip():
    r"""paySign message = appId\ntimeStamp\nnonceStr\npackage\n."""
    priv_pem, pub_pem = _gen_keys()
    client = wx.WeChatPayV3("mch", "wxappid1234", "k" * 32, "serial", priv_pem)
    params = client.build_jsapi_pay_params("prepay_id_xyz")
    assert params["appId"] == "wxappid1234"
    assert params["signType"] == "RSA"
    assert params["prepay_id"] == "prepay_id_xyz"

    msig = f"{params['appId']}\n{params['timeStamp']}\n{params['nonceStr']}\n{params['package']}\n"
    assert _rsa_verify_raw(pub_pem, msig, params["paySign"])

    # Tampered package must fail.
    assert not _rsa_verify_raw(pub_pem, msig.replace("prepay", "PREPAY"), params["paySign"])


# ── Callback resource decryption (AES-256-GCM) ──
def test_decrypt_resource_roundtrip():
    key = "0" * 32  # 32-char APIv3 key = 32 bytes when encoded as UTF-8
    nonce_str = "WxPayNce1234"  # exactly 12 printable ASCII chars → 12 bytes in UTF-8
    nonce_bytes = nonce_str.encode("utf-8")
    assert len(nonce_bytes) == 12
    aad = b"transaction|callback"
    plain = json.dumps(
        {"out_trade_no": "IV0000000042", "transaction_id": "WX123", "trade_state": "SUCCESS"}
    ).encode("utf-8")
    ct = AESGCM(key.encode("utf-8")).encrypt(nonce_bytes, plain, aad)
    resource = {
        "ciphertext": base64.b64encode(ct).decode("ascii"),
        "nonce": nonce_str,
        "associated_data": aad.decode("ascii"),
    }
    decrypted = wx.WeChatPayV3.decrypt_resource(key, resource)
    assert decrypted["out_trade_no"] == "IV0000000042"
    assert decrypted["transaction_id"] == "WX123"


# ─────────────────────────────────────────────────────────────
# 2) Entitlement business rules
# ─────────────────────────────────────────────────────────────

async def _session():
    from db.database import get_session_local
    f = get_session_local()
    if f is None:
        raise RuntimeError("no DB session factory available")
    return f


async def test_grant_credits_stacks():
    f = await _session()
    async with f() as s:
        await grant_membership(s, "u1", PLAN_CATALOG["credits10"])
        await grant_membership(s, "u1", PLAN_CATALOG["credits10"])
        await s.commit()
        m = (await s.execute(select(Membership).where(Membership.user_id == "u1"))).scalars().first()
        assert m.credits_left == 20
        assert m.tier == "credits"


async def test_grant_subscription_extends_from_existing():
    f = await _session()
    async with f() as s:
        await grant_membership(s, "u2", PLAN_CATALOG["basic_monthly"])
        await s.commit()
        m1 = (await s.execute(select(Membership).where(Membership.user_id == "u2"))).scalars().first()
        e1 = m1.expire_at
        assert e1 is not None

        await grant_membership(s, "u2", PLAN_CATALOG["basic_monthly"])
        await s.commit()
        m2 = (await s.execute(select(Membership).where(Membership.user_id == "u2"))).scalars().first()
        e2 = m2.expire_at
        # A second active subscription extends from the existing expiry.
        assert (e2 - e1).days == 30


async def test_grant_lifetime_far_future():
    f = await _session()
    async with f() as s:
        await grant_membership(s, "u3", PLAN_CATALOG["lifetime"])
        await s.commit()
        m = (await s.execute(select(Membership).where(Membership.user_id == "u3"))).scalars().first()
        assert m.expire_at > utcnow() + timedelta(days=36000)
        assert m.tier == "lifetime"


async def test_grant_free_resets_paid():
    f = await _session()
    async with f() as s:
        await grant_membership(s, "u4", PLAN_CATALOG["pro_monthly"])
        await grant_membership(s, "u4", PLAN_CATALOG["free"])
        await s.commit()
        m = (await s.execute(select(Membership).where(Membership.user_id == "u4"))).scalars().first()
        assert m.tier == "free"
        assert m.credits_left == 0
        assert m.expire_at is None


async def test_process_paid_notification_grants():
    f = await _session()
    # Create a pending order.
    order_id = None
    async with f() as s:
        order = Order(user_id="u5", plan_id="pro_monthly", amount_cents=3900, status="pending")
        s.add(order)
        await s.flush()
        order_id = order.id
        await s.commit()
    assert order_id is not None
    out_trade_no = f"IV{order_id:010d}"

    async with f() as s:
        res = await process_paid_notification(s, out_trade_no, "WXTXN1", "SUCCESS")
        await s.commit()
        assert res["ok"] is True
        o = (await s.execute(select(Order).where(Order.id == order_id))).scalars().first()
        assert o.status == "paid"
        assert o.wx_trade_no == "WXTXN1"
        m = (await s.execute(select(Membership).where(Membership.user_id == "u5"))).scalars().first()
        assert m.tier == "subscription"
        assert m.plan_id == "pro_monthly"


async def test_process_paid_notification_idempotent():
    f = await _session()
    order_id = None
    async with f() as s:
        order = Order(user_id="u6", plan_id="credits10", amount_cents=990, status="pending")
        s.add(order)
        await s.flush()
        order_id = order.id
        await s.commit()
    out_trade_no = f"IV{order_id:010d}"

    async with f() as s:
        r1 = await process_paid_notification(s, out_trade_no, "WX1", "SUCCESS")
        await s.commit()
        r2 = await process_paid_notification(s, out_trade_no, "WX1", "SUCCESS")
        await s.commit()
        assert r1["ok"] and r2.get("already_paid") is True
        m = (await s.execute(select(Membership).where(Membership.user_id == "u6"))).scalars().first()
        # credits granted exactly once (+10), not doubled.
        assert m.credits_left == 10


async def test_process_paid_ignores_non_success():
    f = await _session()
    order_id = None
    async with f() as s:
        order = Order(user_id="u7", plan_id="credits10", amount_cents=990, status="pending")
        s.add(order)
        await s.flush()
        order_id = order.id
        await s.commit()
    out_trade_no = f"IV{order_id:010d}"
    async with f() as s:
        res = await process_paid_notification(s, out_trade_no, "WX1", "CLOSED")
        await s.commit()
        assert res.get("ignored") is True
        o = (await s.execute(select(Order).where(Order.id == order_id))).scalars().first()
        assert o.status == "pending"  # untouched
