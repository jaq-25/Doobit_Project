"""Shared 8x8 canvases, and the bearer links that let people into them.

    owner   made it; can publish, invite, remove members, delete
    editor  can publish
    viewer  can point their own boards at it

Access is checked every time a board polls, not just when the target is set, so
removing someone (or revoking their way in) takes effect on their next poll.
An invite is a random secret in a link: expiry, a use count and revocation are
enforced here; only its SHA-256 is stored.
"""
import re
import secrets
import sqlite3

from devices.owners import LimitReached, public_label
from devices.store import ID_ALPHABET, hash_token
from devices.targets import CANVAS_POLL, CANVAS_ID_RE, SimplePoll, frame_etag

FRAME_RE = re.compile(r"^[0-9a-fA-F]{384}$")
INVITE_RE = re.compile(r"^[0-9a-f]{32}$")
BLANK = "000000" * 64
NAME_MAX = 40
MAX_CANVASES = 20        # owned per owner
MAX_MEMBERS = 20         # per canvas
MAX_INVITES = 20         # live ones per canvas
ROLES = ("viewer", "editor")
MIN_BRIGHTNESS = 1
MAX_BRIGHTNESS = 45      # same ceiling the firmware enforces
ONLINE_WINDOW = 120      # a board counts as online if it polled within this many seconds


def clean_name(name):
    if not isinstance(name, str):
        raise ValueError("name must be text")
    name = " ".join(name.split())
    if not 1 <= len(name) <= NAME_MAX or not name.isprintable():
        raise ValueError(f"name must be 1-{NAME_MAX} printable characters")
    return name


def clean_brightness(value):
    """None (leave it alone) or a whole number clamped to MIN..MAX_BRIGHTNESS."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("brightness must be a whole number")
    return max(MIN_BRIGHTNESS, min(MAX_BRIGHTNESS, value))


class Canvases:
    def __init__(self, store):
        self.store = store

    # ---------- canvases ----------

    def create(self, owner_id, name):
        name = clean_name(name)
        now = self.store.now()
        with self.store.tx() as db:
            owned = db.execute("SELECT COUNT(*) FROM canvases WHERE owner_id = ?", (owner_id,)).fetchone()[0]
            if owned >= MAX_CANVASES:
                raise LimitReached("too many canvases")
            for _ in range(5):
                cid = "".join(secrets.choice(ID_ALPHABET) for _ in range(10))
                try:
                    db.execute(
                        "INSERT INTO canvases (id, owner_id, name, frame, version, created_at, updated_at)"
                        " VALUES (?, ?, ?, ?, 1, ?, ?)",
                        (cid, owner_id, name, BLANK, now, now),
                    )
                    return cid
                except sqlite3.IntegrityError:
                    continue
        raise RuntimeError("could not allocate a canvas id")

    def role(self, cid, owner_id):
        """'owner', 'editor', 'viewer', or None (no such canvas or no access)."""
        if owner_id is None or not isinstance(cid, str) or not CANVAS_ID_RE.fullmatch(cid):
            return None
        db = self.store.db()
        row = db.execute("SELECT owner_id FROM canvases WHERE id = ?", (cid,)).fetchone()
        if row is None:
            return None
        if row["owner_id"] == owner_id:
            return "owner"
        member = db.execute(
            "SELECT role FROM canvas_members WHERE canvas_id = ? AND owner_id = ?", (cid, owner_id)
        ).fetchone()
        return member["role"] if member else None

    def get(self, cid, owner_id):
        """The canvas as a dict plus the caller's role, or None without access."""
        role = self.role(cid, owner_id)
        if role is None:
            return None
        row = self.store.db().execute(
            "SELECT id, name, frame, brightness, version, updated_at FROM canvases WHERE id = ?", (cid,)
        ).fetchone()
        return {**dict(row), "role": role}

    def list_for(self, owner_id):
        rows = self.store.db().execute(
            "SELECT id, name, 'owner' AS role, version FROM canvases WHERE owner_id = ?"
            " UNION ALL"
            " SELECT c.id, c.name, m.role, c.version FROM canvas_members m"
            " JOIN canvases c ON c.id = m.canvas_id WHERE m.owner_id = ?"
            " ORDER BY name COLLATE NOCASE",
            (owner_id, owner_id),
        ).fetchall()
        return [dict(r) for r in rows]

    def publish(self, cid, owner_id, frame, brightness=None):
        """Replace the picture (and brightness if given, clamped to 1-45). Returns the new version, or None."""
        if not isinstance(frame, str) or not FRAME_RE.fullmatch(frame):
            raise ValueError("frame must be 384 hex characters")
        brightness = clean_brightness(brightness)
        with self.store.tx() as db:
            if self.role(cid, owner_id) not in ("owner", "editor"):
                return None
            db.execute(
                "UPDATE canvases SET frame = ?, brightness = COALESCE(?, brightness),"
                " version = version + 1, updated_at = ? WHERE id = ?",
                (frame.lower(), brightness, self.store.now(), cid),
            )
            return db.execute("SELECT version FROM canvases WHERE id = ?", (cid,)).fetchone()[0]

    def online_count(self, cid, owner_id):
        """How many claimed boards are polling this canvas right now (anyone with access may ask), or None."""
        if self.role(cid, owner_id) is None:
            return None
        return self.store.db().execute(
            "SELECT COUNT(*) FROM devices WHERE target = ? AND owner_id IS NOT NULL AND revoked_at IS NULL"
            " AND last_seen >= ?", ("canvas:" + cid, self.store.now() - ONLINE_WINDOW)
        ).fetchone()[0]

    def delete(self, cid, owner_id):
        if self.role(cid, owner_id) != "owner":
            return False
        self.store.db().execute("DELETE FROM canvases WHERE id = ?", (cid,))
        return True

    def poll_for(self, cid, owner_id, brightness):
        """What a board owned by `owner_id` should show for this canvas, or None."""
        if self.role(cid, owner_id) is None:
            return None
        row = self.store.db().execute("SELECT frame, brightness FROM canvases WHERE id = ?", (cid,)).fetchone()
        if row["brightness"] is not None:
            brightness = clean_brightness(row["brightness"])   # the canvas's own; else the server default
        return SimplePoll(row["frame"], brightness, CANVAS_POLL, frame_etag(row["frame"], brightness))

    # ---------- invites (owner only) ----------

    def create_invite(self, cid, owner_id, role, hours, uses):
        """Returns {id, token, role, expires_at, max_uses}; the token is shown once."""
        if role not in ROLES:
            raise ValueError("role must be viewer or editor")
        now = self.store.now()
        with self.store.tx() as db:
            if self.role(cid, owner_id) != "owner":
                return None
            live = db.execute(
                "SELECT COUNT(*) FROM invites WHERE canvas_id = ? AND revoked_at IS NULL"
                " AND expires_at > ? AND uses < max_uses", (cid, now)
            ).fetchone()[0]
            if live >= MAX_INVITES:
                raise LimitReached("too many live invites")
            for _ in range(5):
                token = secrets.token_hex(16)
                public_id = public_label()
                try:
                    db.execute(
                        "INSERT INTO invites (token_hash, public_id, canvas_id, role, expires_at,"
                        " max_uses, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (hash_token(token), public_id, cid, role, now + hours * 3600, uses, now),
                    )
                    return {"id": public_id, "token": token, "role": role,
                            "expires_at": now + hours * 3600, "max_uses": uses}
                except sqlite3.IntegrityError:
                    continue
        raise RuntimeError("could not allocate an invite")

    def invites(self, cid, owner_id):
        if self.role(cid, owner_id) != "owner":
            return None
        rows = self.store.db().execute(
            "SELECT public_id AS id, role, expires_at, uses, max_uses FROM invites"
            " WHERE canvas_id = ? AND revoked_at IS NULL AND expires_at > ? AND uses < max_uses"
            " ORDER BY created_at", (cid, self.store.now())
        ).fetchall()
        return [dict(r) for r in rows]

    def revoke_invite(self, cid, owner_id, public_id):
        if self.role(cid, owner_id) != "owner":
            return False
        cur = self.store.db().execute(
            "UPDATE invites SET revoked_at = ? WHERE canvas_id = ? AND public_id = ? AND revoked_at IS NULL",
            (self.store.now(), cid, public_id),
        )
        return cur.rowcount == 1

    def redeem(self, token, owner_id):
        """Use an invite link. Returns (canvas_id, role), or None if it is not usable.

        Joining something you already have equal or better access to costs no use."""
        if not isinstance(token, str) or not INVITE_RE.fullmatch(token):
            return None
        now = self.store.now()
        with self.store.tx() as db:
            inv = db.execute(
                "SELECT canvas_id, role, uses, max_uses FROM invites"
                " WHERE token_hash = ? AND revoked_at IS NULL AND expires_at > ?",
                (hash_token(token), now),
            ).fetchone()
            if inv is None:
                return None
            cid = inv["canvas_id"]
            mine = self.role(cid, owner_id)
            if mine == "owner" or mine == "editor" or (mine == "viewer" and inv["role"] == "viewer"):
                return cid, mine
            if inv["uses"] >= inv["max_uses"]:
                return None
            if mine is None:
                members = db.execute(
                    "SELECT COUNT(*) FROM canvas_members WHERE canvas_id = ?", (cid,)
                ).fetchone()[0]
                if members >= MAX_MEMBERS:
                    raise LimitReached("this canvas is full")
            db.execute("UPDATE invites SET uses = uses + 1 WHERE token_hash = ?", (hash_token(token),))
            db.execute(
                "INSERT OR REPLACE INTO canvas_members (canvas_id, owner_id, role, joined_at)"
                " VALUES (?, ?, ?, ?)", (cid, owner_id, inv["role"], now),
            )
            return cid, inv["role"]

    # ---------- members ----------

    def members(self, cid, owner_id):
        if self.role(cid, owner_id) != "owner":
            return None
        rows = self.store.db().execute(
            "SELECT o.public_id AS id, m.role, m.joined_at FROM canvas_members m"
            " JOIN owners o ON o.id = m.owner_id WHERE m.canvas_id = ? ORDER BY m.joined_at", (cid,)
        ).fetchall()
        return [dict(r) for r in rows]

    def remove_member(self, cid, caller_id, member):
        """The owner removes anyone; anyone can remove themselves with member='me'."""
        db = self.store.db()
        if member == "me":
            cur = db.execute("DELETE FROM canvas_members WHERE canvas_id = ? AND owner_id = ?", (cid, caller_id))
            return cur.rowcount == 1
        if self.role(cid, caller_id) != "owner":
            return False
        cur = db.execute(
            "DELETE FROM canvas_members WHERE canvas_id = ? AND owner_id ="
            " (SELECT id FROM owners WHERE public_id = ?)", (cid, member)
        )
        return cur.rowcount == 1
