"""0.2.0 door checks (plan items B1-B3): Agent Zero's bell reaches every phone's what-is-new list, a
progress bar does not, a reply makes no row (stage4_checks), and the socket's `inbox` event. Called
from door_gate.run_checks after stage4_checks, with the door_gate module as `door`. Needs phones D, C.
Every refusal or absence has a CONTROL that is served.
"""

from __future__ import annotations

import json
import secrets
import time

from chat_checks import Probe, types
from stage4_checks import _rows, _wait

BELL = "/api/notification_create"     # Agent Zero's own route behind its web login


def _bell(web, kind: str, message: str, title: str = "", nid: str = "") -> bool:
    status, body = web.api(BELL, {"type": kind, "message": message, "title": title, "id": nid})
    return status == 200 and isinstance(body, dict) and body.get("success") is not False


def bell_checks(base: str, name: str, web, keys: dict, door) -> None:
    record, phone = door.record, door.phone
    key_d, key_c = keys.get("D", ""), keys.get("C", "")
    if not key_d or not key_c:
        record("bell: two paired phones are left from the earlier checks", False, str(list(keys)))
        return
    dev_d, dev_c = key_d.split(".")[0], key_c.split(".")[0]

    def alerts(dev, where, *params) -> list:
        return _rows(door, name, "SELECT kind, level, title, preview, context_id, task_uuid FROM inbox "
                     f"WHERE device_id=? AND kind='alert' AND {where}", dev, *params)

    phone(base, "GET", "/inbox_unread_count", key=key_d)          # the first sync ever sets the mark
    mark = _rows(door, name, "SELECT v FROM meta WHERE k='alert_mark'")
    record("bell: the first read sets the copy mark (what the bell held before is not news)", bool(mark), str(mark))

    # B2: one warning -> one alert row per phone, with Agent Zero's title, message and level
    tag = "door alert " + secrets.token_hex(4)
    made = _bell(web, "warning", tag, "Door title")
    s, b = phone(base, "GET", "/inbox_list?limit=100", key=key_d)
    item = next((i for i in b.get("items", []) if i.get("preview") == tag), {}) if isinstance(b, dict) else {}
    both = (len(alerts(dev_d, "preview=?", tag)), len(alerts(dev_c, "preview=?", tag)))
    record("bell: a warning on Agent Zero's bell is ONE alert row per phone with its title, message and level",
           made and s == 200 and item.get("kind") == "alert" and item.get("level") == "warning"
           and item.get("title") == "Door title" and item.get("context_id") is None and item.get("task_uuid") is None
           and item.get("read") is False and both == (1, 1), f"made={made} {s} item={item} rows={both}")
    phone(base, "GET", "/inbox_list", key=key_d)
    again = (len(alerts(dev_d, "preview=?", tag)), len(alerts(dev_c, "preview=?", tag)))
    record("bell: reading the list again copies nothing twice", again == (1, 1), str(again))

    # progress bars are left out (James's choice 1A); CONTROL: an info item of the same call is copied
    p_tag, i_tag = "door progress " + secrets.token_hex(4), "door info " + secrets.token_hex(4)
    p_made, i_made = _bell(web, "progress", p_tag), _bell(web, "info", i_tag)
    phone(base, "GET", "/inbox_unread_count", key=key_d)
    p_rows, i_rows = alerts(dev_d, "preview=?", p_tag), alerts(dev_d, "preview=?", i_tag)
    record("bell: a progress item gives no row (CONTROL: an info item sent the same way gives one, titled 'Info')",
           p_made and i_made and p_rows == [] and len(i_rows) == 1 and i_rows[0][2] == "Info",
           f"progress={p_rows} info={i_rows}")

    # Agent Zero's web page draws an item as HTML; the phone gets its words, never the markup or a web
    # button (MEASURED on the 0.2.0 rig: "page reload recommended" brought its Reload button's HTML)
    h_tag = "door html " + secrets.token_hex(4)
    _bell(web, "warning", f"<b>{h_tag}</b> &amp; more<div><button type=\"button\">Reload page</button></div>",
          "<i>Door</i> title")
    phone(base, "GET", "/inbox_unread_count", key=key_d)
    h_rows = alerts(dev_d, "preview LIKE ?", h_tag + "%")
    record("bell: an HTML item reaches the phone as plain words, the web-page button left out "
           "(CONTROL: its words are kept)",
           [(r[2], r[3]) for r in h_rows] == [("Door title", f"{h_tag} & more")], str(h_rows))

    # the same id sent again is a new alert (Agent Zero updates the item in place, with a new time)
    nid = "door-id-" + secrets.token_hex(3)
    _bell(web, "error", "door first send", "Same id", nid)
    phone(base, "GET", "/inbox_unread_count", key=key_d)
    time.sleep(0.05)
    _bell(web, "error", "door second send", "Same id", nid)
    phone(base, "GET", "/inbox_unread_count", key=key_d)
    same = _rows(door, name, "SELECT preview FROM inbox WHERE device_id=? AND source_key LIKE ? ORDER BY id",
                 dev_d, f"alert:{nid}:%")
    record("bell: an item sent again under the same id is a second row (CONTROL: the first send is the first row)",
           [r[0] for r in same] == ["door first send", "door second send"], str(same))

    # with no phone call and no socket: Agent Zero's job loop copies it within its 60 s tick
    j_tag = "door job loop " + secrets.token_hex(4)
    t0 = time.monotonic()
    _bell(web, "error", j_tag)
    got = _wait(lambda: alerts(dev_c, "preview=?", j_tag), 75, 1.0)
    took = round(time.monotonic() - t0, 1)
    record("bell: with no phone connected the job loop copies an item within 62 s (no phone call made)",
           bool(got) and took <= 62, f"took={took}s rows={got}")

    socket_checks(base, name, web, key_d, dev_d, door)
    upgrade_checks(base, name, key_d, dev_d, door)


def socket_checks(base, name, web, key_d, dev_d, door) -> None:
    """B3: the `inbox` event after the hello, then within 5 s of a new row, and not while nothing changes."""
    record = door.record
    steps = [{"op": "connect", "id": "d"},
             {"op": "hello", "id": "d", "data": {"key": key_d, "contract": door.CONTRACT}},
             {"op": "wait_events", "id": "d", "type": "inbox", "timeout": 10},
             {"op": "sleep", "s": 6}, {"op": "mark", "name": "quiet"},
             {"op": "sleep", "s": 8}]
    probe = Probe(name, door.PY, steps)
    quiet = probe.wait_mark("quiet", 40)
    t0 = time.time()
    tag = "door socket " + secrets.token_hex(4)
    _bell(web, "warning", tag)
    rec = probe.finish(60).get("d", {})
    events = [e for e in rec.get("events", []) if isinstance(e.get("data"), dict) and e["data"].get("type") == "inbox"]
    first = events[0]["data"] if events else {}
    db_unread = _rows(door, name, "SELECT COUNT(*) FROM inbox WHERE device_id=? AND read_at IS NULL", dev_d)
    record("ws inbox: the first `inbox` event comes right after the hello with no context_id",
           quiet and bool(first) and "context_id" not in first and isinstance(first.get("unread"), int)
           and first.get("newest_id", 0) > 0, f"quiet={quiet} first={first} all={types(rec)}")
    before = [e for e in events if e["wall"] < t0]
    after = [e for e in events if e["wall"] >= t0]
    lag = round(after[0]["wall"] - t0, 2) if after else None
    record("ws inbox: a new alert row reaches an open socket within 5 s, unread +1 (CONTROL: no event while "
           "nothing changed)",
           len(before) == 1 and len(after) == 1 and lag is not None and lag <= 5
           and after[0]["data"]["unread"] == first.get("unread", -9) + 1
           and after[0]["data"]["newest_id"] > first.get("newest_id", 0)
           and db_unread and after[0]["data"]["unread"] == db_unread[0][0],
           f"lag={lag} before={len(before)} after={[e['data'] for e in after]} db={db_unread}")


def upgrade_checks(base, name, key_d, dev_d, door) -> None:
    """A data file of plugin 0.1.x (schema 1: no `level`, `reply` rows) is upgraded at the next call."""
    record = door.record
    door.sql(name, "ALTER TABLE inbox DROP COLUMN level")
    door.sql(name, "UPDATE meta SET v='1' WHERE k='schema_version'")
    door.sql(name, "INSERT INTO inbox(device_id, kind, context_id, title, preview, source_key, created_at) "
                   "VALUES(?, 'reply', 'old', 'old reply', 'old', ?, ?)", dev_d, "reply:old:" + secrets.token_hex(3),
             time.time())
    old = _rows(door, name, "SELECT COUNT(*) FROM inbox WHERE kind='reply'")
    s, b = door.phone(base, "GET", "/inbox_list?limit=100", key=key_d)
    cols = [r[1] for r in _rows(door, name, "SELECT * FROM pragma_table_info('inbox')")]
    left = _rows(door, name, "SELECT COUNT(*) FROM inbox WHERE kind='reply'")
    version = _rows(door, name, "SELECT v FROM meta WHERE k='schema_version'")
    record("upgrade: a 0.1.x data file gets `level`, loses its reply rows and says schema 2 (CONTROL: it had a reply row "
           "and the list still answers)",
           old and old[0][0] >= 1 and s == 200 and "level" in cols and left == [[0]] and version == [["2"]]
           and all("level" in i for i in b.get("items", [])),
           f"old={old} {s} cols={cols} left={left} version={version}")
