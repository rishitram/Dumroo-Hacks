"""Agent keys and signed messages.

An agent's id is a hash of its public key, so there is no username to steal:
to act as an agent you need its private key.
"""
import hashlib
import json
import secrets
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)


def id_from_key(public_key: str) -> str:
    return "ag_" + hashlib.sha256(bytes.fromhex(public_key)).hexdigest()[:12]


def _bytes_to_sign(agent, action, body, nonce):
    return json.dumps([agent, action, body, nonce], sort_keys=True).encode()


@dataclass(frozen=True)
class Message:
    agent: str
    action: str
    body: dict
    nonce: str
    signature: str

    def signed_by(self, public_key: str) -> bool:
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key))
        data = _bytes_to_sign(self.agent, self.action, self.body, self.nonce)
        try:
            key.verify(bytes.fromhex(self.signature), data)
        except (InvalidSignature, ValueError):
            return False
        return True


class Identity:
    def __init__(self):
        self._key = Ed25519PrivateKey.generate()
        self.public_key = self._key.public_key().public_bytes_raw().hex()
        self.id = id_from_key(self.public_key)

    def sign(self, action: str, body: dict, claim_id: str | None = None) -> Message:
        # claim_id is only there so the impersonation attack can lie about who it is
        agent = claim_id or self.id
        nonce = secrets.token_hex(8)
        sig = self._key.sign(_bytes_to_sign(agent, action, body, nonce))
        return Message(agent, action, body, nonce, sig.hex())
