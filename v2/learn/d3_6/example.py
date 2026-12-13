import hashlib
import hmac

SECRET = "shared-with-jira"
seen: set[str] = set()


def sign(body: bytes) -> str:
    return "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()


def receive(body: bytes, signature: str) -> str:
    if not hmac.compare_digest(sign(body).encode(), signature.encode()):
        return "401 bad signature"
    key = hashlib.sha256(body).hexdigest()[:8]  # same bytes, same key
    if key in seen:
        return "200 duplicate"
    seen.add(key)
    return "200 accepted"


body = b'{"webhookEvent": "jira:issue_updated", "issue": {"key": "SCRUM-1"}}'
print(receive(body, sign(body)))  # accepted
print(receive(body, sign(body)))  # Jira retried: duplicate
print(receive(body + b" ", sign(body)))  # body changed after signing: bad signature
