"""Lock the news so only the app can read it, and sign it so the app knows it is ours."""
import base64, os
from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MAGIC, BLOCK, MAX = b"BRF1", 16384, 400_000
RAW = (serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def b64(text):
    raw = base64.b64decode(text.strip(), validate=True)
    if len(raw) != 32:
        raise ValueError("a key has the wrong length")
    return raw


def pad(data):
    data = len(data).to_bytes(4, "big") + data
    return data + bytes(-len(data) % BLOCK)


def unpad(data):
    size = int.from_bytes(data[:4], "big")
    if size > len(data) - 4:
        raise ValueError("bad padding")
    return data[4:4 + size]


def seal(news, lock_key, sign_key):
    """File layout: BRF1, 12 random bytes, locked news, 64-byte signature of everything before it."""
    nonce = os.urandom(12)
    body = MAGIC + nonce + AESGCM(lock_key).encrypt(nonce, pad(news), MAGIC)
    if len(body) + 64 > MAX:
        raise ValueError("news file too big")
    return body + Ed25519PrivateKey.from_private_bytes(sign_key).sign(body)


def unseal(blob, lock_key, check_key):
    if not 100 < len(blob) <= MAX or blob[:4] != MAGIC:
        raise ValueError("not a news file")
    try:
        Ed25519PublicKey.from_public_bytes(check_key).verify(blob[-64:], blob[:-64])
        return unpad(AESGCM(lock_key).decrypt(blob[4:16], blob[16:-64], MAGIC))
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
