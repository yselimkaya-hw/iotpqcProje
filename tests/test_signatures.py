import pytest

from src import signatures as sig

# Standartlardaki (açık anahtar, imza) boyutları. Falcon-512'de imza değişken: yalnızca üst sınır.
EXPECTED = {
    "Falcon-512": (897, None),
    "Falcon-padded-512": (897, 666),
    "ML-DSA-44": (1312, 2420),
    "ML-DSA-65": (1952, 3309),
    "SLH-DSA-SHA2-128s": (32, 7856),
    "Ed25519": (32, 64),
}


def test_all_project_algorithms_are_covered():
    assert set(sig.ALGORITHMS) == set(EXPECTED)


@pytest.mark.parametrize("alg", sig.ALGORITHMS)
def test_sign_verify_and_sizes(alg):
    public_key, secret_key = sig.keygen(alg)
    other_public_key, _ = sig.keygen(alg)
    signature = sig.sign(alg, b"mesaj", secret_key)

    assert sig.verify(alg, b"mesaj", signature, public_key)
    assert not sig.verify(alg, b"mesaK", signature, public_key)         # mesaj değişti
    assert not sig.verify(alg, b"mesaj", signature, other_public_key)   # yanlış anahtar
    tampered = signature[:-1] + bytes([signature[-1] ^ 1])
    assert not sig.verify(alg, b"mesaj", tampered, public_key)          # imza değişti

    pk_size, sig_size = EXPECTED[alg]
    assert len(public_key) == pk_size
    if sig_size is None:
        assert len(signature) <= sig.max_signature_size(alg)
    else:
        assert len(signature) == sig_size
