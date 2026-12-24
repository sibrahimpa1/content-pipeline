"""Who is calling, and what they may do.

Tokens: the server stores only SHA-256 hashes, as CADENCE_TOKENS="nora:<hash>,sam:<hash>"
(`python -m cadence token nora` makes a pair). Put your identity provider in front, or replace
Tokens.user, for SSO.

Roles: a request carries a user; the user has one role; each action names the
roles allowed to do it."""
import hashlib
import hmac
import secrets


class Forbidden(Exception):
    pass


class Roles:
    def __init__(self, users, permissions):
        self.users, self.permissions = users, permissions  # users: {id: {name, role}}, permissions: {action: [roles]}

    def user(self, user_id):
        if user_id not in self.users:
            raise Forbidden("unknown user")
        return dict(self.users[user_id], id=user_id)

    def can(self, user_id, action):
        return user_id in self.users and self.users[user_id]["role"] in self.permissions.get(action, [])

    def require(self, user_id, action):
        u = self.user(user_id)
        if u["role"] not in self.permissions.get(action, []):
            allowed = ", ".join(self.permissions.get(action, [])) or "nobody"
            raise Forbidden(f"{u['name']} ({u['role']}) can't {action}; allowed: {allowed}")
        return u

    def matrix(self):
        roles = sorted({u["role"] for u in self.users.values()})
        return {"roles": roles, "actions": {a: [r in rs for r in roles] for a, rs in self.permissions.items()}}


class Tokens:
    def __init__(self, spec=""):
        self.hashes = []
        for pair in filter(None, (s.strip() for s in (spec or "").split(","))):
            user, _, digest = pair.partition(":")
            if not user or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                raise ValueError("CADENCE_TOKENS must be user:sha256hex pairs separated by commas")
            self.hashes.append((user, digest))

    @staticmethod
    def make():
        token = secrets.token_urlsafe(32)
        return token, hashlib.sha256(token.encode()).hexdigest()

    def user(self, header):
        """The user a Bearer header belongs to, or None. Every hash is compared, so timing says nothing."""
        scheme, _, token = (header or "").partition(" ")
        got = hashlib.sha256(token.strip().encode()).hexdigest()
        found = None
        for user, digest in self.hashes:
            if hmac.compare_digest(got, digest):
                found = user
        return found if scheme.lower() == "bearer" else None
