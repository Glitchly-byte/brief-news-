"""Lock the news so only the app can read it, and sign it so the app knows it is ours."""
import base64, hashlib, os
from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature, encode_dss_signature
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MAGIC, BLOCK, MAX = b"BRF2", 16384, 400_000
RAW = (serialization.Encoding.Raw, serialization.PublicFormat.Raw)
POINT = (serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
CURVE = ec.SECP256R1()
ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


def b64(text, sizes=(32,)):
    raw = base64.b64decode(text.strip(), validate=True)
    if len(raw) not in sizes:
        raise ValueError("a key has the wrong length")
    return raw


def keys_from(password):
    """Both private keys come from one password, so there is only one secret to look after."""
    if len(password) < 20:
        raise SystemExit("NEWS_PASSWORD is too short. Use at least 20 characters.")
    seed = hashlib.scrypt(password.encode(), salt=b"brief-news keys v1", n=2 ** 17, r=8, p=1, maxmem=2 ** 28, dklen=80)
    return ec.derive_private_key(int.from_bytes(seed[:48], "big") % (ORDER - 1) + 1, CURVE), seed[48:]


def pad(data):
    data = len(data).to_bytes(4, "big") + data
    return data + bytes(-len(data) % BLOCK)


def unpad(data):
    size = int.from_bytes(data[:4], "big")
    if size > len(data) - 4:
        raise ValueError("bad padding")
    return data[4:4 + size]


def _news_key(shared, sender, receiver):
    return HKDF(hashes.SHA256(), 32, None, MAGIC + sender + receiver).derive(shared)


def seal(news, app_key, sign_key):
    """File layout: BRF2, 65-byte one-time key, 12 random bytes, locked news, 64-byte signature of everything before it."""
    once = ec.generate_private_key(CURVE)
    sender = once.public_key().public_bytes(*POINT)
    key = _news_key(once.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(CURVE, app_key)), sender, app_key)
    nonce = os.urandom(12)
    body = MAGIC + sender + nonce + AESGCM(key).encrypt(nonce, pad(news), MAGIC)
    if len(body) + 64 > MAX:
        raise ValueError("news file too big")
    r, s = decode_dss_signature(sign_key.sign(body, ec.ECDSA(hashes.SHA256())))
    return body + r.to_bytes(32, "big") + s.to_bytes(32, "big")


def unseal(blob, app_private, check_key):
    """What the app does. Kept here so the tests can check both ends agree."""
    if not 200 < len(blob) <= MAX or blob[:4] != MAGIC:
        raise ValueError("not a news file")
    try:
        sig = encode_dss_signature(int.from_bytes(blob[-64:-32], "big"), int.from_bytes(blob[-32:], "big"))
        check_key.verify(sig, blob[:-64], ec.ECDSA(hashes.SHA256()))
        sender = blob[4:69]
        shared = app_private.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(CURVE, sender))
        key = _news_key(shared, sender, app_private.public_key().public_bytes(*POINT))
        return unpad(AESGCM(key).decrypt(blob[69:81], blob[81:-64], MAGIC))
    except (InvalidSignature, InvalidTag):
        raise ValueError("wrong signature or key")


def _box_key(shared, sender, receiver):
    return HKDF(hashes.SHA256(), 32, None, b"brief-news handover" + sender + receiver).derive(shared)


def hand_over(data, receiver):
    """Lock data for the publish job. The collect job needs no secret to do this."""
    mine = X25519PrivateKey.generate()
    sender = mine.public_key().public_bytes(*RAW)
    key = _box_key(mine.exchange(X25519PublicKey.from_public_bytes(receiver)), sender, receiver)
    return sender + AESGCM(key).encrypt(bytes(12), data, None)


def take_over(blob, secret):
    me = X25519PrivateKey.from_private_bytes(secret)
    key = _box_key(me.exchange(X25519PublicKey.from_public_bytes(blob[:32])), blob[:32], me.public_key().public_bytes(*RAW))
    return AESGCM(key).decrypt(bytes(12), blob[32:], None)
