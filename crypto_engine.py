import base64
import json
import os
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.hazmat.primitives import serialization
from cryptography.exceptions import InvalidSignature

PRIVATE_KEY_FILE = "railway_private.pem"
PUBLIC_KEY_FILE = "railway_public.pem"

def init_keys():
    """Creates Ed25519 keypair once if not present."""
    if os.path.exists(PRIVATE_KEY_FILE) and os.path.exists(PUBLIC_KEY_FILE):
        return load_keys()

    private_key = ed25519.Ed25519PrivateKey.generate()
    public_key = private_key.public_key()

    with open(PRIVATE_KEY_FILE, "wb") as f:
        f.write(
            private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )

    with open(PUBLIC_KEY_FILE, "wb") as f:
        f.write(
            public_key.public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        )
    return private_key, public_key

def load_keys():
    with open(PRIVATE_KEY_FILE, "rb") as f:
        private_key = serialization.load_pem_private_key(f.read(), password=None)
    with open(PUBLIC_KEY_FILE, "rb") as f:
        public_key = serialization.load_pem_public_key(f.read())
    return private_key, public_key

def sign_ticket(payload: dict) -> str:
    """Signs a compact ticket payload and returns a Base64-encoded JSON envelope."""
    private_key, _ = init_keys()
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    signature = private_key.sign(canonical)
    envelope = {
        "p": payload,
        "s": base64.urlsafe_b64encode(signature).decode("utf-8"),
    }
    return json.dumps(envelope, separators=(",", ":"))

def verify_ticket_signature(qr_text: str):
    """
    Verifies Ed25519 signature offline using only the public key.
    Returns (is_valid: bool, payload: dict | None, message: str)
    """
    try:
        envelope = json.loads(qr_text)
        payload = envelope["p"]
        sig_b64 = envelope["s"]
        signature = base64.urlsafe_b64decode(sig_b64.encode("utf-8"))
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")

        _, public_key = init_keys()
        public_key.verify(signature, canonical)
        return True, payload, "VALID_SIGNATURE"
    except InvalidSignature:
        return False, None, "FORGED_SIGNATURE: Digital signature does not match Indian Railways public key."
    except Exception as e:
        return False, None, f"INVALID_PAYLOAD: {str(e)}"
