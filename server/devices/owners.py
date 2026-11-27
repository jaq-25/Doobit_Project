"""Owners, browser sessions and one-time sign-in codes. No emails, no passwords.

An *owner* is just a random identity held by a browser through a session cookie.
A Doobit is claimed by whoever types the code the board is showing, so the board
in your hand is the password. Pressing BOOT on any board you own gives you a new
session on any browser: nothing to recover, nothing to forget.

Only SHA-256 hashes of session secrets are stored.
"""
import re
import secrets
import sqlite3
from dataclasses import dataclass

from devices import codes
from devices.store import ID_ALPHABET, ID_LEN, hash_token

SESSION_TTL = 30 * 86400        # a session lasts 30 days from last use
SESSION_TOUCH = 3600            # ...and is extended at most once an hour (fewer writes)
MAX_SESSIONS = 10               # per owner; the oldest are dropped
MAX_BOARDS = 25                 # per owner
SESSION_RE = re.compile(r"^[0-9a-f]{64}$")


class LimitReached(Exception):
    """A per-owner cap was hit (boards, canvases, members, invites)."""


@dataclass(frozen=True)
class SignedIn:
    owner_id: int
    board_id: str


def public_label():
    return "".join(secrets.choice(ID_ALPHABET) for _ in range(ID_LEN))


class Owners:
    def __init__(self, store):
        self.store = store

    # ---------- owners and sessions ----------

    def create_owner(self, db=None):
        db = db or self.store.db()
        now = self.store.now()
        for _ in range(5):
            try:
                return db.execute(
                    "INSERT INTO owners (public_id, created_at) VALUES (?, ?)", (public_label(), now)
                ).lastrowid
            except sqlite3.IntegrityError:
                continue
        raise RuntimeError("could not allocate an owner id")

    def delete_owner(self, owner_id):
        """Remove a brand-new, still-empty owner (an invite that turned out to be dead)."""
        with self.store.tx() as db:
            db.execute("UPDATE devices SET owner_id = NULL WHERE owner_id = ?", (owner_id,))
            db.execute("DELETE FROM owners WHERE id = ?", (owner_id,))

    def start_session(self, owner_id):
        """A new session. Returns the cookie value, which is never stored."""
        token = secrets.token_hex(32)
        now = self.store.now()
        with self.store.tx() as db:
            db.execute(
                "INSERT INTO sessions (token_hash, owner_id, created_at, last_used, expires_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (hash_token(token), owner_id, now, now, now + SESSION_TTL),
            )
            db.execute(
                "DELETE FROM sessions WHERE owner_id = ? AND token_hash NOT IN"
                " (SELECT token_hash FROM sessions WHERE owner_id = ? ORDER BY created_at DESC LIMIT ?)",
                (owner_id, owner_id, MAX_SESSIONS),
            )
        return token

    def owner_for_session(self, token):
        """The owner id for this cookie value, or None."""
        if not isinstance(token, str) or not SESSION_RE.fullmatch(token):
            return None
        now = self.store.now()
        row = self.store.db().execute(
            "SELECT owner_id, last_used FROM sessions WHERE token_hash = ? AND expires_at > ?",
            (hash_token(token), now),
        ).fetchone()
        if row is None:
            return None
        if now - row["last_used"] >= SESSION_TOUCH:
            self.store.db().execute(
                "UPDATE sessions SET last_used = ?, expires_at = ? WHERE token_hash = ?",
                (now, now + SESSION_TTL, hash_token(token)),
            )
        return row["owner_id"]

    def end_session(self, token):
        if isinstance(token, str) and SESSION_RE.fullmatch(token):
            self.store.db().execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(token),))

    # ---------- sign-in codes ----------

    def start_code(self, device):
        """Draw a fresh code for this board (replacing any older one). Returns it."""
        now = self.store.now()
        with self.store.tx() as db:
            db.execute("DELETE FROM signin_codes WHERE expires_at <= ? OR device_hash = ?",
                       (now, device.token_hash))
            for _ in range(10):
                code = codes.new_code()
                try:
                    db.execute(
                        "INSERT INTO signin_codes (device_hash, code, expires_at) VALUES (?, ?, ?)",
                        (device.token_hash, code, now + codes.CODE_TTL),
                    )
                    return code
                except sqlite3.IntegrityError:
                    continue      # another board is showing this exact code right now
        raise RuntimeError("could not draw a sign-in code")

    def active_code(self, device):
        row = self.store.db().execute(
            "SELECT code FROM signin_codes WHERE device_hash = ? AND expires_at > ?",
            (device.token_hash, self.store.now()),
        ).fetchone()
        return row["code"] if row else None

    def complete_signin(self, code, session_owner):
        """Spend a code. Returns SignedIn, or None if no board is showing it.

        * the board already has an owner  -> you become that owner (you are holding the board)
        * the board is unclaimed          -> it joins your current owner, or a new one is made
        A code is single use: it is deleted the moment it is matched."""
        now = self.store.now()
        with self.store.tx() as db:
            db.execute("DELETE FROM signin_codes WHERE expires_at <= ?", (now,))
            row = db.execute("SELECT device_hash FROM signin_codes WHERE code = ?", (code,)).fetchone()
            if row is None:
                return None
            device = db.execute(
                "SELECT public_id, owner_id FROM devices WHERE token_hash = ? AND revoked_at IS NULL",
                (row["device_hash"],),
            ).fetchone()
            if device is None:
                db.execute("DELETE FROM signin_codes WHERE device_hash = ?", (row["device_hash"],))
                return None
            owner = device["owner_id"]
            if owner is None:
                owner = session_owner if session_owner is not None else self.create_owner(db)
                boards = db.execute("SELECT COUNT(*) FROM devices WHERE owner_id = ?", (owner,)).fetchone()[0]
                if boards >= MAX_BOARDS:
                    raise LimitReached("too many boards")
                db.execute("UPDATE devices SET owner_id = ? WHERE token_hash = ?", (owner, row["device_hash"]))
            db.execute("DELETE FROM signin_codes WHERE device_hash = ?", (row["device_hash"],))
            return SignedIn(owner, device["public_id"])
