"""Device registry on SQLite: who has enrolled, and what each board shows.

Design rules (they are what keeps this cheap on a Pi and easy to grow):
  * The table is keyed by SHA-256(token). A poll is one indexed lookup, and a
    leaked database cannot be replayed as a login (the tokens themselves are
    never stored).
  * Nothing personal is stored: no IP address, MAC address or Wi-Fi name.
  * `last_seen` is written at most every TOUCH_EVERY seconds per device, not on
    every poll. The write path matters more than the read path on an SD card.
  * Schema changes are numbered MIGRATIONS applied at startup, so a new
    feature is one appended entry. Keep them ADDITIVE (new tables or columns):
    an older release then still runs on a newer database, which is what makes
    a code rollback safe.
  * SQLite in WAL mode with one connection per thread suits gunicorn
    `-w 1 --threads N`. Moving to Postgres later means rewriting this file only.
"""
import hashlib
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Optional

TOKEN_RE = re.compile(r"[0-9a-f]{64}")
FW_RE = re.compile(r"[0-9A-Za-z._-]{1,16}")
ID_ALPHABET = "abcdefghijklmnopqrstuvwxyz234567"
ID_LEN = 8

TOUCH_EVERY = 60             # seconds between last_seen writes per device (also the 'online' resolution)
UNCLAIMED_CAP = 100         # hard cap on unclaimed boards; the enrol route trims the longest-silent ones past it
PRUNE_AFTER = 30 * 86400     # unclaimed devices silent this long are deleted
PRUNE_EVERY = 3600           # at most one prune sweep per hour
FIRST_OPEN_TRIES = 8         # attempts at the one-off WAL switch + migration (about 1.4 s in all)
LIVE_WINDOW = 30             # a board that polled within this many seconds counts as online (polls are capped near 5 s)
KEEP_SPENT_INVITES = 7 * 86400   # expired or revoked invites are kept this long, then deleted

# Append only. Index n holds the statements that take the schema from n to n+1.
MIGRATIONS = [
    [
        """CREATE TABLE devices (
               token_hash TEXT PRIMARY KEY,   -- sha256 hex of the 64-hex token
               public_id  TEXT NOT NULL UNIQUE,
               owner_id   INTEGER,            -- NULL = unclaimed
               target     TEXT NOT NULL,      -- 'league:afl', 'league:nba:Dallas Mavericks', ...
               fw         TEXT,
               created_at INTEGER NOT NULL,
               last_seen  INTEGER NOT NULL,
               revoked_at INTEGER
           ) WITHOUT ROWID""",
        "CREATE INDEX devices_idle ON devices (owner_id, last_seen)",
    ],
    # 2: owners (a browser identity), sessions, one-time sign-in codes, canvases.
    [
        """CREATE TABLE owners (
               id         INTEGER PRIMARY KEY,
               public_id  TEXT NOT NULL UNIQUE,   -- opaque label other canvas members may see
               created_at INTEGER NOT NULL
           )""",
        """CREATE TABLE sessions (
               token_hash TEXT PRIMARY KEY,       -- sha256 of the cookie value
               owner_id   INTEGER NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
               created_at INTEGER NOT NULL,
               last_used  INTEGER NOT NULL,
               expires_at INTEGER NOT NULL
           ) WITHOUT ROWID""",
        "CREATE INDEX sessions_owner ON sessions (owner_id, created_at)",
        """CREATE TABLE signin_codes (
               device_hash TEXT PRIMARY KEY,      -- devices.token_hash: one live code per board
               code        TEXT NOT NULL,
               expires_at  INTEGER NOT NULL
           ) WITHOUT ROWID""",
        "CREATE UNIQUE INDEX signin_codes_code ON signin_codes (code)",
        """CREATE TABLE canvases (
               id         TEXT PRIMARY KEY,       -- public random id
               owner_id   INTEGER NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
               name       TEXT NOT NULL,
               frame      TEXT NOT NULL,          -- 384 hex chars, same as a poll frame
               version    INTEGER NOT NULL,
               created_at INTEGER NOT NULL,
               updated_at INTEGER NOT NULL
           ) WITHOUT ROWID""",
        "CREATE INDEX canvases_owner ON canvases (owner_id)",
        """CREATE TABLE canvas_members (
               canvas_id TEXT NOT NULL REFERENCES canvases(id) ON DELETE CASCADE,
               owner_id  INTEGER NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
               role      TEXT NOT NULL CHECK (role IN ('viewer', 'editor')),
               joined_at INTEGER NOT NULL,
               PRIMARY KEY (canvas_id, owner_id)
           ) WITHOUT ROWID""",
        "CREATE INDEX canvas_members_owner ON canvas_members (owner_id)",
        """CREATE TABLE invites (
               token_hash TEXT PRIMARY KEY,       -- sha256 of the link secret
               public_id  TEXT NOT NULL UNIQUE,   -- what the owner sees when revoking
               canvas_id  TEXT NOT NULL REFERENCES canvases(id) ON DELETE CASCADE,
               role       TEXT NOT NULL CHECK (role IN ('viewer', 'editor')),
               expires_at INTEGER NOT NULL,
               max_uses   INTEGER NOT NULL,
               uses       INTEGER NOT NULL DEFAULT 0,
               created_at INTEGER NOT NULL,
               revoked_at INTEGER
           ) WITHOUT ROWID""",
        "CREATE INDEX invites_canvas ON invites (canvas_id)",
    ],
    # 3: per-canvas brightness. NULL = server default, so existing canvases behave as before. Additive.
    [
        "ALTER TABLE canvases ADD COLUMN brightness INTEGER",
    ],
    # 4: per-board power, sleep schedule (minutes after local midnight), timezone, league brightness. Additive.
    [
        "ALTER TABLE devices ADD COLUMN power INTEGER NOT NULL DEFAULT 1",
        "ALTER TABLE devices ADD COLUMN sleep_on INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE devices ADD COLUMN sleep_start INTEGER NOT NULL DEFAULT 1365",
        "ALTER TABLE devices ADD COLUMN sleep_end INTEGER NOT NULL DEFAULT 465",
        "ALTER TABLE devices ADD COLUMN tz TEXT",
        "ALTER TABLE devices ADD COLUMN tz_offset INTEGER",
        "ALTER TABLE devices ADD COLUMN brightness INTEGER",
    ],
]

SETTING_COLS = ("power", "sleep_on", "sleep_start", "sleep_end", "tz", "tz_offset", "brightness")

COLUMNS = "token_hash, public_id, owner_id, target, fw, created_at, last_seen"


@dataclass(frozen=True)
class Device:
    token_hash: str
    public_id: str
    owner_id: Optional[int]
    target: str
    fw: Optional[str]
    created_at: int
    last_seen: int


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def clean_fw(value):
    """Firmware version header -> a short safe string, or None."""
    if value and FW_RE.fullmatch(value):
        return value
    return None


def _migrate(conn):
    """Bring the schema up to date. Safe if two processes start at once."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        for number in range(version, len(MIGRATIONS)):
            for statement in MIGRATIONS[number]:
                conn.execute(statement)
            conn.execute(f"PRAGMA user_version = {number + 1}")
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:      # BEGIN itself can fail ("locked"); then there is nothing to undo
            conn.execute("ROLLBACK")
        raise


def _first_open(conn):
    """Switch to WAL and migrate, once per process.

    Changing journal mode needs a moment of exclusive access, and SQLite does NOT wait
    (the busy timeout is ignored) if another connection is mid-write: a server cold start,
    or a deploy check opening the file beside a running server, could fail with "database is
    locked". So it is retried briefly; the file stays in WAL mode afterwards."""
    for attempt in range(FIRST_OPEN_TRIES):
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            _migrate(conn)
            return
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc) or attempt == FIRST_OPEN_TRIES - 1:
                raise
            time.sleep(0.05 * (attempt + 1))


class DeviceStore:
    def __init__(self, path, clock=time.time):
        self.path = path
        self._clock = clock
        self._local = threading.local()
        self._open_lock = threading.Lock()
        self._migrated = False
        self._last_prune = 0.0
        self._live = {}              # token_hash -> time of its last poll. Memory only: no disk writes (single gunicorn worker)

    # ---------- connection ----------

    def _conn(self):
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = self._open()
            self._local.conn = conn
        return conn

    def _open(self):
        conn = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        with self._open_lock:        # the first connection sets up; the others wait, then just use it
            if not self._migrated:
                _first_open(conn)
                self._migrated = True
        return conn

    def close(self):
        """Close the calling thread's connection (the server just keeps them open)."""
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None

    def now(self):
        return int(self._clock())

    def db(self):
        """The calling thread's connection, for the owners/canvases modules."""
        return self._conn()

    @contextmanager
    def tx(self):
        """All-or-nothing group of statements. Writers queue behind BEGIN IMMEDIATE."""
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT")

    # ---------- device lifecycle ----------

    def create(self, target, fw=None):
        """Register a new device. Returns (public_id, token); the token is
        shown to the caller once and only its hash is kept."""
        now = int(self._clock())
        for _ in range(5):
            token = secrets.token_hex(32)
            public_id = "".join(secrets.choice(ID_ALPHABET) for _ in range(ID_LEN))
            try:
                self._conn().execute(
                    "INSERT INTO devices (token_hash, public_id, target, fw, created_at, last_seen)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (hash_token(token), public_id, target, fw, now, now),
                )
                return public_id, token
            except sqlite3.IntegrityError:
                continue   # a public_id collision; draw again
        raise RuntimeError("could not allocate a device id")

    def trim_unclaimed(self):
        """Hard cap: keep at most UNCLAIMED_CAP unclaimed boards, dropping the longest-silent first.
        Called by the enrol route after a board registers (not by create(), so tooling can still bulk-create)."""
        db = self._conn()
        n = db.execute("SELECT COUNT(*) FROM devices WHERE owner_id IS NULL").fetchone()[0]
        if n <= UNCLAIMED_CAP:
            return 0
        rows = db.execute(
            "SELECT token_hash FROM devices WHERE owner_id IS NULL ORDER BY last_seen, created_at LIMIT ?",
            (n - UNCLAIMED_CAP,),
        ).fetchall()
        for r in rows:
            db.execute("DELETE FROM signin_codes WHERE device_hash = ?", (r["token_hash"],))
            db.execute("DELETE FROM devices WHERE token_hash = ?", (r["token_hash"],))
            self._live.pop(r["token_hash"], None)
        return len(rows)

    def authenticate(self, token):
        """The device this token belongs to, or None. Unknown and revoked look the same."""
        if not isinstance(token, str) or not TOKEN_RE.fullmatch(token):
            return None
        row = self._conn().execute(
            f"SELECT {COLUMNS} FROM devices WHERE token_hash = ? AND revoked_at IS NULL",
            (hash_token(token),),
        ).fetchone()
        return Device(**dict(row)) if row else None

    def touch(self, device, fw=None):
        """Record that the device was seen, writing at most every TOUCH_EVERY seconds."""
        now = int(self._clock())
        self._live[device.token_hash] = now      # every poll, however rarely last_seen is written
        fw_changed = fw is not None and fw != device.fw
        if now - device.last_seen < TOUCH_EVERY and not fw_changed:
            return
        self._conn().execute(
            "UPDATE devices SET last_seen = ?, fw = COALESCE(?, fw) WHERE token_hash = ?",
            (now, fw, device.token_hash),
        )

    def live_count_for_canvas(self, canvas_id):
        """How many boards (anyone's) are polling this canvas right now."""
        now = int(self._clock())
        for key in [k for k, t in self._live.items() if now - t > 3600]:
            self._live.pop(key, None)
        rows = self._conn().execute(
            "SELECT token_hash FROM devices WHERE target = ? AND revoked_at IS NULL", ("canvas:" + canvas_id,)
        ).fetchall()
        return sum(1 for r in rows if now - self._live.get(r["token_hash"], -LIVE_WINDOW - 1) <= LIVE_WINDOW)

    # ---------- housekeeping ----------

    def prune(self):
        """Delete what has expired. Returns how many silent unclaimed devices went."""
        now = self.now()
        db = self._conn()
        cur = db.execute(
            "DELETE FROM devices WHERE owner_id IS NULL AND last_seen < ?", (now - PRUNE_AFTER,)
        )
        removed = cur.rowcount
        db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        db.execute("DELETE FROM signin_codes WHERE expires_at <= ?", (now,))
        db.execute(
            "DELETE FROM invites WHERE expires_at <= ? OR revoked_at <= ?",
            (now - KEEP_SPENT_INVITES, now - KEEP_SPENT_INVITES),
        )
        db.execute(
            "DELETE FROM owners WHERE created_at < ?"
            " AND id NOT IN (SELECT owner_id FROM devices WHERE owner_id IS NOT NULL)"
            " AND id NOT IN (SELECT owner_id FROM canvases)"
            " AND id NOT IN (SELECT owner_id FROM canvas_members)"
            " AND id NOT IN (SELECT owner_id FROM sessions)",
            (now - PRUNE_AFTER,),
        )
        return removed

    def maybe_prune(self):
        now = self._clock()
        if now - self._last_prune < PRUNE_EVERY:
            return
        self._last_prune = now
        self.prune()

    def backup(self, dest_path):
        """Consistent copy of the live database (safe while the server runs)."""
        dest = sqlite3.connect(dest_path)
        try:
            self._conn().backup(dest)
        finally:
            dest.close()

    # ---------- admin (used by tools/devicectl.py, later by the website) ----------

    def count(self):
        return self._conn().execute("SELECT COUNT(*) FROM devices").fetchone()[0]

    def recent(self, limit=20):
        rows = self._conn().execute(
            f"SELECT {COLUMNS} FROM devices ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [Device(**dict(r)) for r in rows]

    def set_target(self, public_id, target):
        cur = self._conn().execute(
            "UPDATE devices SET target = ? WHERE public_id = ?", (target, public_id)
        )
        return cur.rowcount == 1

    def revoke(self, public_id):
        cur = self._conn().execute(
            "UPDATE devices SET revoked_at = ? WHERE public_id = ? AND revoked_at IS NULL",
            (int(self._clock()), public_id),
        )
        return cur.rowcount == 1

    # ---------- what the website needs (an owner's own boards) ----------

    def by_hash(self, token_hash):
        row = self._conn().execute(
            f"SELECT {COLUMNS} FROM devices WHERE token_hash = ? AND revoked_at IS NULL", (token_hash,)
        ).fetchone()
        return Device(**dict(row)) if row else None

    def boards_of(self, owner_id):
        rows = self._conn().execute(
            f"SELECT {COLUMNS} FROM devices WHERE owner_id = ? AND revoked_at IS NULL"
            " ORDER BY created_at", (owner_id,)
        ).fetchall()
        return [Device(**dict(r)) for r in rows]

    def board_of(self, owner_id, public_id):
        """One of this owner's boards, or None. Someone else's board looks the same as no board."""
        row = self._conn().execute(
            f"SELECT {COLUMNS} FROM devices WHERE public_id = ? AND owner_id = ? AND revoked_at IS NULL",
            (public_id, owner_id),
        ).fetchone()
        return Device(**dict(row)) if row else None

    def set_board_target(self, owner_id, public_id, target):
        cur = self._conn().execute(
            "UPDATE devices SET target = ? WHERE public_id = ? AND owner_id = ? AND revoked_at IS NULL",
            (target, public_id, owner_id),
        )
        return cur.rowcount == 1

    def release_board(self, owner_id, public_id, default_target):
        """Give a board up: it becomes unclaimed again and shows the default."""
        cur = self._conn().execute(
            "UPDATE devices SET owner_id = NULL, target = ?, power = 1, sleep_on = 0, sleep_start = 1365,"
            " sleep_end = 465, tz = NULL, tz_offset = NULL, brightness = NULL"
            " WHERE public_id = ? AND owner_id = ?",
            (default_target, public_id, owner_id),
        )
        return cur.rowcount == 1

    # ---- per-board settings ----
    def frame_settings(self, token):
        """Settings for the board holding this token (for the poll hook), or None."""
        if not isinstance(token, str) or not TOKEN_RE.fullmatch(token):
            return None
        row = self._conn().execute(
            "SELECT target, owner_id,"
            " EXISTS(SELECT 1 FROM signin_codes c WHERE c.device_hash = devices.token_hash AND c.expires_at > ?) AS code_live, "
            + ", ".join(SETTING_COLS) + " FROM devices WHERE token_hash = ? AND revoked_at IS NULL",
            (self.now(), hash_token(token)),
        ).fetchone()
        return dict(row) if row else None

    def settings_for_boards(self, owner_id):
        rows = self._conn().execute(
            "SELECT public_id, " + ", ".join(SETTING_COLS) + " FROM devices WHERE owner_id = ? AND revoked_at IS NULL",
            (owner_id,),
        ).fetchall()
        return {r["public_id"]: {c: r[c] for c in SETTING_COLS} for r in rows}

    def set_board_settings(self, owner_id, public_id, changes):
        cols = [c for c in changes if c in SETTING_COLS]
        if not cols:
            return self.board_of(owner_id, public_id) is not None
        cur = self._conn().execute(
            "UPDATE devices SET " + ", ".join(f"{c} = ?" for c in cols)
            + " WHERE public_id = ? AND owner_id = ? AND revoked_at IS NULL",
            [changes[c] for c in cols] + [public_id, owner_id],
        )
        return cur.rowcount == 1
