"""Keys, pairing codes and the limit on wrong tries.

A phone gets ONE key and ONE device ID at pairing. The server keeps only the key's SHA-256. The
phone sends `X-A0Pocket-Key: <device_id>.<key>` on every keyed call. No decision is ever made from
the caller's address or from an `X-Forwarded-For` header.

Wrong tries: 10 wrong keys for one device ID in a minute lock that ID until the oldest of them is a
minute old, and the GOOD key is refused during that wait too. Wrong keys for an unknown ID share
one bucket (a removed phone is an unknown ID, so it can see 429 before 401). Wrong pairing codes
share one bucket for all callers: a stranger who keeps sending 10 wrong codes a minute blocks all
pairing for as long as they keep it up (the wait ends a minute after they stop), and can never pair.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time

from usr.plugins.a0_pocket.helpers import store

KEY_HEADER = "X-A0Pocket-Key"
MAX_FAILS = 10
WINDOW_S = 60
CODE_TTL_S = 600
MAX_OPEN_CODES = 5
NAME_MAX = 60
LAST_SEEN_EVERY_S = 60
CODE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32: no I, L, O, U
CODE_DECODE = str.maketrans({"O": "0", "I": "1", "L": "1"})
PAIR_BUCKET = "pair"
UNKNOWN_ID_BUCKET = "key:*"
ID_SHAPE = re.compile(r"ph-[0-9a-f]{6,16}")


class AuthError(Exception):
    def __init__(self, status: int, code: str, message: str, device_id: str = "", **extra):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message
        self.device_id = device_id
        self.extra = extra


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _locked_for(con, bucket: str, now: float) -> int:
    """Seconds left in the wait, or 0."""
    rows = con.execute(
        "SELECT at FROM attempts WHERE bucket=? AND at>? ORDER BY at", (bucket, now - WINDOW_S)
    ).fetchall()
    if len(rows) < MAX_FAILS:
        return 0
    return max(1, int(rows[-MAX_FAILS]["at"] + WINDOW_S - now) + 1)


def _fail(con, bucket: str, now: float) -> None:
    con.execute("INSERT INTO attempts(bucket, at) VALUES(?, ?)", (bucket, now))
    con.execute("DELETE FROM attempts WHERE at<?", (now - 3600,))


def _too_many(wait: int, device_id: str = "") -> AuthError:
    return AuthError(429, "too_many_attempts",
                     f"Too many wrong tries. Wait {wait} seconds, then try again.",
                     device_id=device_id, retry_after=wait)


# ---- pairing codes -------------------------------------------------------------------------

def normalize_code(code: str) -> str:
    return "".join(c for c in str(code).upper() if c.isalnum()).translate(CODE_DECODE)


def make_code() -> tuple[str, float]:
    """A new one-time code (shown as ABCD-EFGH) and when it ends. At most MAX_OPEN_CODES are open;
    a new one ends the oldest."""
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    now = time.time()
    expires = now + CODE_TTL_S
    with store.connect(write=True) as con:
        con.execute("DELETE FROM pair_codes WHERE expires_at<? AND used_at IS NULL", (now - 86400,))
        open_rows = con.execute(
            "SELECT code_sha256 FROM pair_codes WHERE used_at IS NULL AND expires_at>? "
            "ORDER BY created_at", (now,)).fetchall()
        for row in open_rows[: max(0, len(open_rows) - MAX_OPEN_CODES + 1)]:
            con.execute("UPDATE pair_codes SET expires_at=? WHERE code_sha256=?",
                        (now, row["code_sha256"]))
        con.execute("INSERT INTO pair_codes(code_sha256, created_at, expires_at) VALUES(?, ?, ?)",
                    (sha256(raw), now, expires))
    return f"{raw[:4]}-{raw[4:]}", expires


def pair(code: str, device_name: str, app_version: str, contract: str) -> dict:
    """Trade a one-time code for a device ID and a key. Raises AuthError."""
    name = " ".join(str(device_name or "").split())[:NAME_MAX]
    norm = normalize_code(code)
    if not norm or not name:
        raise AuthError(400, "bad_request", "Send the pairing code and a name for this phone.")
    now = time.time()
    with store.connect(write=True) as con:
        wait = _locked_for(con, PAIR_BUCKET, now)
        if wait:
            raise _too_many(wait)
        device_id = ""
        for _ in range(20):
            candidate = "ph-" + secrets.token_hex(8)
            if not con.execute("SELECT 1 FROM devices WHERE id=?", (candidate,)).fetchone():
                device_id = candidate
                break
        if not device_id:
            raise RuntimeError("could not make a free device id")
        used = con.execute(
            "UPDATE pair_codes SET used_at=?, used_by=? "
            "WHERE code_sha256=? AND used_at IS NULL AND expires_at>?",
            (now, device_id, sha256(norm), now)).rowcount
        if used != 1:
            _fail(con, PAIR_BUCKET, now)
            failure = AuthError(401, "code_invalid",
                                "This pairing code does not work. It is wrong, used or older than "
                                "10 minutes. Make a new code on the A0 Pocket page in Agent Zero.")
        else:
            failure = None
            key = secrets.token_urlsafe(32)
            con.execute(
                "INSERT INTO devices(id, name, key_sha256, created_at, last_seen, app_version, "
                "contract) VALUES(?, ?, ?, ?, ?, ?, ?)",
                (device_id, name, sha256(key), now, now, str(app_version or "")[:40],
                 str(contract or "")[:10]))
    if failure:
        raise failure
    return {"device_id": device_id, "key": key}


# ---- keys ----------------------------------------------------------------------------------

def verify(header_value: str | None, contract: str | None) -> dict:
    """The device row for a good key. Raises AuthError (401 or 429)."""
    if not header_value:
        raise AuthError(401, "key_missing",
                        f"This call needs the phone's key in the {KEY_HEADER} header. Pair the "
                        "phone on the A0 Pocket page in Agent Zero.")
    device_id, _, key = str(header_value).strip().partition(".")
    now = time.time()
    with store.connect(write=True) as con:
        row = con.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone() if key else None
        if row is None:
            wait = _locked_for(con, UNKNOWN_ID_BUCKET, now)
            if wait:
                raise _too_many(wait)
            _fail(con, UNKNOWN_ID_BUCKET, now)
            failure = _invalid(device_id)
        else:
            bucket = "key:" + row["id"]
            wait = _locked_for(con, bucket, now)
            if wait:
                raise _too_many(wait, row["id"])
            if hmac.compare_digest(sha256(key), row["key_sha256"]):
                if not row["last_seen"] or now - row["last_seen"] >= LAST_SEEN_EVERY_S or \
                        (contract and contract != row["contract"]):
                    con.execute("UPDATE devices SET last_seen=?, contract=? WHERE id=?",
                                (now, str(contract or row["contract"] or "")[:10], row["id"]))
                return dict(row)
            _fail(con, bucket, now)
            failure = _invalid(row["id"])
    raise failure


def _invalid(device_id: str) -> AuthError:
    """A claimed ID is echoed and logged only when it has the shape of an ID, so a key sent
    without its `<id>.` part is never written anywhere."""
    return AuthError(401, "key_invalid",
                     "This phone's key is not valid on this server. It was removed or never paired. "
                     "Pair the phone again on the A0 Pocket page in Agent Zero.",
                     device_id=device_id if ID_SHAPE.fullmatch(device_id) else "")


def count_call(device_id: str, error: bool) -> None:
    now = time.time()
    minute = int(now // 60)
    with store.connect(write=True) as con:
        con.execute(
            "INSERT INTO calls(device_id, minute, calls, errors) VALUES(?, ?, 1, ?) "
            "ON CONFLICT(device_id, minute) DO UPDATE SET calls=calls+1, errors=errors+excluded.errors",
            (device_id, minute, 1 if error else 0))
        con.execute("DELETE FROM calls WHERE minute<?", (minute - 1440,))


# ---- the page's list -----------------------------------------------------------------------

def list_devices() -> list[dict]:
    since = int(time.time() // 60) - 1440
    with store.connect() as con:
        rows = con.execute(
            "SELECT d.id, d.name, d.app_version, d.contract, d.created_at, d.last_seen, "
            "COALESCE(SUM(c.calls), 0) AS calls_24h, COALESCE(SUM(c.errors), 0) AS errors_24h "
            "FROM devices d LEFT JOIN calls c ON c.device_id=d.id AND c.minute>=? "
            "GROUP BY d.id ORDER BY d.created_at", (since,)).fetchall()
    return [dict(r) for r in rows]


def remove_device(device_id: str) -> bool:
    with store.connect(write=True) as con:
        gone = con.execute("DELETE FROM devices WHERE id=?", (str(device_id),)).rowcount
        for table in ("calls", "inbox", "device_tz"):
            con.execute(f"DELETE FROM {table} WHERE device_id=?", (str(device_id),))
    return gone == 1


def remove_all() -> int:
    with store.connect(write=True) as con:
        n = con.execute("DELETE FROM devices").rowcount
        for table in ("calls", "inbox", "device_tz"):
            con.execute(f"DELETE FROM {table}")
    return n


def device_exists(device_id: str) -> bool:
    """The live socket's re-check: a removed phone's stream ends within 5 s."""
    with store.connect() as con:
        return con.execute("SELECT 1 FROM devices WHERE id=?", (str(device_id),)).fetchone() is not None


def device_tz(device_id: str) -> str | None:
    """This phone's time zone (client_info), or None: then a new task takes Agent Zero's own zone."""
    with store.connect() as con:
        row = con.execute("SELECT tz FROM device_tz WHERE device_id=?", (str(device_id),)).fetchone()
    return row["tz"] if row else None


def set_device_tz(device_id: str, tz: str) -> None:
    with store.connect(write=True) as con:
        con.execute("INSERT OR REPLACE INTO device_tz(device_id, tz) VALUES(?, ?)", (str(device_id), tz))
