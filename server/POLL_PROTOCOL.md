# Doobit Poll Protocol

The contract between a Doobit and the server. Keep it small and stable: every
device in the field speaks it, and firmware is the hard part to update.

Two generations live side by side:

| | Endpoint family | Who uses it | Identity |
|---|---|---|---|
| **v1** | `/v1/<league>/frame`, legacy `/afl/matchup` | boards already in the field | none (the URL picks the sport) |
| **v2** | `/v2/enroll`, `/v2/frame`, `/v2/signin` | firmware V2 | per-device secret token |

**Naming note.** "v2" is the *endpoint family* (device identity). The JSON body of a
frame is unchanged and still says `"v":1`, so the same parser serves both. `v` only
changes if the frame body itself changes incompatibly.

---

# Part 1: v1 (unchanged, keep serving)

## Request

```
GET /v1/<league>/frame[?team=<name>]
If-None-Match: "<etag from last 200>"
```

## Responses

**200** (display changed or first request)

```json
{"v":1,"b":20,"poll":15,"f":"<384 hex chars>"}
```

| Field | Meaning | Why it is in the poll |
|---|---|---|
| `v` | Body version | Lets the server change the format without bricking old firmware. Device ignores versions it doesn't know and keeps its last frame. |
| `f` | 64 pixels x 6 hex chars, row-major, 8x8 | The server renders; the firmware stays dumb and identical for every sport. 384 B vs ~600 B for the old nested array. |
| `b` | Brightness 0-255 | Cheap (a few bytes) and must apply with the frame it belongs to. The device clamps it (V2 firmware: max 45). |
| `poll` | Seconds until the next request | Server controls load: 15s live, ~30-300s counting down to kick-off, 300s after full time. A quiet league costs almost nothing. |
| `sl` (optional) | `1` = sleep: blank the display, no `f` needed | Lets the server blank a device (night hours, user setting) without a reflash. |
| `ETag` header | Hash of `f` + `b` | Enables 304s. Deliberately excludes `poll`, which drifts every second before kick-off. |

**304** (nothing changed): empty body, still carrying `X-Doobit-Poll: <seconds>`, so the interval can change without a new frame.

**503** + `Retry-After`: no data (upstream down, no cache). Device keeps its last frame and retries after that many seconds.

**404**: unknown league. Device keeps its last frame.

---

# Part 2: v2 (device identity)

Goal: the firmware has **no sport or canvas baked in**. It proves who it is with a
secret token; the server decides what that device shows (a league feed, or a shared
canvas) and the owner changes it from the website. No account, no email.

```
Doobit --enroll once--> server issues secret token, device stores it in flash
Doobit --GET /v2/frame + token--> server looks up the device's target, renders, replies
Owner presses BOOT --POST /v2/signin--> server draws a one-time code ON THE BOARD
Owner types the code on the website --> browser session (the server never saw a password)
```

## Identity

* The **token** is 32 random bytes written as 64 lowercase hex characters, created by
  the server (CSPRNG) and returned **once**, at enrolment.
* The server stores only a **SHA-256 hash** of it (a 256-bit random value needs no
  slow hash). The device keeps the token in flash (NVS).
* The token is sent as a header on every v2 request, only ever over verified TLS:

```
X-Doobit-Token: <64 hex>
X-Doobit-Fw: 2.0.0
```

* A new board is **unowned**. It shows the server's default frame until someone claims it
  with a sign-in code. Unclaimed devices that never poll again can be deleted after ~30 days.
* A factory reset forgets the token. The board re-enrols as a **new** device; the old
  record is orphaned (and can only be reached again with its owner's recovery key).

## POST /v2/enroll

Called once, when the device has no token.

```
POST /v2/enroll
Content-Type: application/json
X-Doobit-Fw: 2.0.0

{}
```

**201** (200 also accepted)

```json
{"v":1,"id":"k7f2m9qx","tok":"<64 hex>"}
```

| Field | Meaning |
|---|---|
| `id` | Short public name for the device, for the website to display. Never used for auth. The device ignores it. |
| `tok` | The secret. Device validates it is exactly 64 hex characters before saving. |

**429** + `Retry-After` when enrolling too fast; device keeps trying with backoff.
The server limits it (default 10 per client per hour and 300 per hour in total, set by
`DOOBIT_ENROLL_PER_IP_HOUR` / `DOOBIT_ENROLL_PER_HOUR`) because anyone can call it; a Cloudflare
rate-limiting rule in front of it is a good extra.

## GET /v2/frame

Identical to the v1 frame request/response (same body, `ETag`/304, `poll`, `Retry-After`)
except the sport or canvas is chosen by the device's **target** on the server, and the
token header is required.

| Status | Meaning | Device action |
|---|---|---|
| 200 | New frame | Apply (after validating), store ETag |
| 304 | Unchanged | Keep frame, take `X-Doobit-Poll` |
| 401 | Token unknown or revoked | Keep frame. After 3 in a row, **forget the token and enrol again** (the server database may have been reset) |
| 429 / 503 | Slow down / no data | Keep frame, wait `Retry-After` |
| other / network | Failure | Keep frame, exponential backoff |

### The poll cap (why a switch shows up in under 10 s)

A board only learns that its target changed when it next wakes, and it sleeps for whatever its
last answer said. A finished game says 300 s, so without a cap, switching a board away from one
could take 5 minutes. **On `/v2/frame` the server never asks for more than `DOOBIT_MAX_POLL`
seconds (default 5)**, in the body's `poll` and in `X-Doobit-Poll`, whatever the content. The v1
routes are unchanged (they cannot be switched, so slow polling is harmless there).

Worst case from "owner picks something else" to "board shows it" is the cap, plus up to 10%
jitter, plus one fetch: about 8 s measured in simulation (see below), under the 10 s goal.
Most switches land in about half that. No firmware change is needed: the firmware already
obeys `poll` and will not go below its own 5 s floor, so values under 5 behave as 5.

Cost: a board makes about 12 requests a minute instead of 2 to 4. Almost all are empty 304s
answered from the in-memory feed cache, so the cost is requests, not data or upstream traffic.
Failed upstream fetches with nothing cached are remembered for 5 s so a feed outage is not
hammered at this rate. If the fleet outgrows the Pi, raise `DOOBIT_MAX_POLL` (15 s still
gives a worst case near 20 s) and restart; no reflash.

After a 503 ("no data") the server now says to retry in 10 s (it was 30), for the same reason.

## POST /v2/signin

Sent when the owner holds BOOT for about 3 seconds and lets go (the device accepts a release between 2.5 and 6 s, so a knock or a long factory-reset hold never triggers it). Header token required, empty body.

**202** `{"v":1,"ttl":60}`: the server has created a one-time sign-in code for this
device and will **serve it as ordinary frames** on `GET /v2/frame` for `ttl` seconds.
The device does no drawing of its own: after a 202 it clears its ETag and polls again
within a second, then follows the normal `poll` field.

**429** + `Retry-After`: too many requests. Device flashes red and does nothing else.

The device ignores presses closer together than 10 s.

### Code format (server draws it; can change without a reflash)

* 8 symbols from `R G B Y C M` (red, green, blue, yellow, cyan, magenta): about 20.7 bits.
* Layout: 4 columns x 2 rows of blocks, each block 2 pixels wide x 4 tall,
  read left to right, then top to bottom, board the same way up as the Doobit logo.
  (The Wi-Fi setup password uses a *different* layout: 4x4 blocks of 2x2.)
* The code frame is sent at brightness 30 and `poll` 5, so a board that keeps its normal
  interval still picks the code up within seconds and returns to its normal picture
  within about 5 s of the code being used or expiring.
* Single use, expires after `ttl` (60 s). Two boards never show the same live code.
* **How guessing is limited.** The website is given only the code, with no board
  identifier, so "3 wrong attempts burn the code" cannot be attributed to one board. Instead,
  wrong codes are limited **per client** (5 per 10 minutes) and **in total** (30 per minute); a
  right code is refused while the client is locked out. A blind guess succeeds with probability
  (live codes) / 6^8 per try, and a code only exists while someone is physically pressing the button.
* The code gives access to *that board only*. Whoever types it becomes the board's owner
  (see OWNERS_AND_CANVASES.md); a board that already has an owner signs you in as that owner.

## What the server must also do (not firmware, listed so both sides agree)

* Hash tokens; never log them. Return the same 401 for unknown and revoked tokens.
* Let the owner change a device's target (`league:<id>[:team]` or `canvas:<id>`) and revoke a device.
  (Built: `POST /api/boards/<id>/target`, `.../release`. Revoking a board outright is still an admin
  action: `doobit-devices revoke <id>`.)
* Canvas invites are bearer links with a role (viewer/editor), an expiry and a use count, revocable.
  (Built: see OWNERS_AND_CANVASES.md.)

## Targets

What a board shows is its `target`, kept on the server and changed from the website:

| Target | Shows | `poll` |
|---|---|---|
| `league:<id>` / `league:<id>:<team>` | that league's featured game, or that team's | per game state (15 s live), capped on v2 (see above) |
| `canvas:<id>` | a shared 8x8 picture | 10 s, capped on v2 (see above) |

A canvas is shown only while the board's owner still has access to it (owner, or member by
invite). If the canvas is deleted, or access is removed, the board falls back to the server's
default league on its next poll, so it never goes dark. An unclaimed board never shows a canvas.

---

# Device rules (all versions)

1. Store the last `ETag`; send it as `If-None-Match`.
2. Sleep `max(5, min(600, poll))` seconds. Clamp so a bad value can't hang or hammer.
3. Never blank the display on an error; keep the last frame.
4. Add jitter (+/- 10%) so a fleet doesn't poll in lockstep.
5. **Verify the server certificate** (pinned root CA) and keep a correct clock.
6. Reject bodies over 2 KB; clamp brightness to a device-side maximum.
7. Never follow redirects. Never send the token anywhere except the API host.

## What is deliberately NOT in the poll

* Team names, scores, game ids, targets: the server already used them to draw the frame. Debug view lives at `/v1/<league>/state`.
* Per-device config (league, team, canvas): server-side, changed from the website.
* Anything personal. The device sends only its token and firmware version: **no MAC address, no Wi-Fi name, no location**. The token identifies a device, not a person.

## Versioning

Additive changes (new optional fields) stay at body `v:1`; devices ignore unknown keys.
Anything breaking bumps `v`, and a device that does not know the version keeps its last frame.
