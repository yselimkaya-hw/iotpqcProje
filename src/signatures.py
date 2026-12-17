"""Altı imza algoritması için tek, ortak arayüz.

Deney kodu hangi kütüphanenin kullanıldığını bilmek zorunda kalmasın diye
liboqs (PQC) ve cryptography (Ed25519) aynı üç fonksiyonun arkasına konur:
    keygen(alg)                          -> (public_key, secret_key)
    sign(alg, message, secret_key)       -> signature
    verify(alg, message, signature, public_key) -> bool
"""

import os
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

# liboqs-python kütüphaneyi bulamazsa internetten kendisi indirip derler.
# Bunu istemiyoruz: hangi sürümle ölçüm yaptığımız belli olmalı. Bu yüzden
# yolu biz veriyoruz ve dosya yoksa açık bir hata veriyoruz.
_PREFIX = Path(__file__).resolve().parent.parent / ".local"
if not (_PREFIX / "lib" / "liboqs.so").exists():
    raise RuntimeError("liboqs bulunamadı. Önce scripts/install_liboqs.sh çalıştırın.")
os.environ["OQS_INSTALL_PATH"] = str(_PREFIX)

import oqs  # noqa: E402  (OQS_INSTALL_PATH ayarlandıktan sonra yüklenmeli)

ED25519 = "Ed25519"

# Projede kullanılan ad -> liboqs içindeki ad
_OQS_NAMES = {
    "Falcon-512": "Falcon-512",                  # değişken uzunluk
    "Falcon-padded-512": "Falcon-padded-512",    # sabit 666 byte
    "ML-DSA-44": "ML-DSA-44",
    "ML-DSA-65": "ML-DSA-65",
    "SLH-DSA-SHA2-128s": "SLH_DSA_PURE_SHA2_128S",
}

ALGORITHMS = [*_OQS_NAMES, ED25519]


def keygen(alg: str) -> tuple[bytes, bytes]:
    """Yeni anahtar çifti üretir: (açık anahtar, gizli anahtar)."""
    if alg == ED25519:
        key = Ed25519PrivateKey.generate()
        return key.public_key().public_bytes_raw(), key.private_bytes_raw()
    with oqs.Signature(_OQS_NAMES[alg]) as signer:
        public_key = signer.generate_keypair()
        return public_key, signer.export_secret_key()


def sign(alg: str, message: bytes, secret_key: bytes) -> bytes:
    """Mesajı imzalar. Falcon-512'de imza boyutu çağrıdan çağrıya değişir."""
    if alg == ED25519:
        return Ed25519PrivateKey.from_private_bytes(secret_key).sign(message)
    with oqs.Signature(_OQS_NAMES[alg], secret_key) as signer:
        return signer.sign(message)


def verify(alg: str, message: bytes, signature: bytes, public_key: bytes) -> bool:
    """İmza geçerliyse True döner."""
    if alg == ED25519:
        try:
            Ed25519PublicKey.from_public_bytes(public_key).verify(signature, message)
            return True
        except InvalidSignature:
            return False
    with oqs.Signature(_OQS_NAMES[alg]) as verifier:
        return bool(verifier.verify(message, signature, public_key))


def max_signature_size(alg: str) -> int:
    """Kütüphanenin bildirdiği en büyük imza boyutu (byte)."""
    if alg == ED25519:
        return 64
    with oqs.Signature(_OQS_NAMES[alg]) as signer:
        return signer.details["length_signature"]
