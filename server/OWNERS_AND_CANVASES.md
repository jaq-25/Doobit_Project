# Owners, sign-in and shared canvases

How a person gets from "a board on the desk" to "my partner's board shows what I just painted",
with no email, no password and nothing sensitive stored.

```
Board  --BOOT 3 s--> POST /v2/signin ---> server draws a one-time colour code ON the board
Browser <-- you read the 8 colours and tap them on https://led.thedoobitproject.com/app/
Browser --POST /api/signin {"code"}--> session cookie. The board is now yours.
You paint a canvas, press Publish, point a board at it, and send a link to your partner.
Partner opens the link, signs in with THEIR board's code, points THEIR board at the canvas.
```

## The ideas

* **Owner** = a random identity held by a browser through a session cookie. Not a person, not an
  email, not a password. It is created the first time you sign in or open an invite link.
* **The board in your hand is the password.** Only someone who can see the board can read its code.
  Press BOOT on any board you own, on any browser, and you are back in: there is nothing to recover.
* **Canvas** = an 8x8 picture (384 hex chars, same as a poll frame) with a name.
  Roles: `owner` (paint, invite, remove people, delete), `editor` (paint), `viewer` (look, point their own board at it).
* **Invite** = a link `https://led.thedoobitproject.com/app/#join=<32 hex>`. The secret sits after `#`, so
  browsers never send it to the server in the page request and it is not in the access logs. It has a role, an
  expiry (1 h to 30 days), a use count (1 to 50), and can be revoked. Only its SHA-256 is stored; it is shown once.

Sign-in rules (physical possession decides):

| You enter a code from a board that is... | Result |
|---|---|
| unclaimed, and you are signed in | the board joins your owner |
| unclaimed, and you are not signed in | a new owner is created and the board joins it |
| already owned | you become that owner (a new session replaces the old one) |

## What is stored (SQLite, `/var/lib/doobit/doobit.db`)

`owners` (opaque label + created), `sessions` (hash of cookie, expiry), `signin_codes` (one per board, 60 s),
`canvases`, `canvas_members`, `invites` (hash of secret), plus the existing `devices`. No IP address, name,
email, MAC or Wi-Fi name. Rate limiting is in memory only. Expired sessions, codes, spent invites and abandoned
owners are swept at most hourly (a sweep runs when a board enrols or asks for a code); unused owners and silent unclaimed boards go after 30 days.

## The website API (`/api/*`, JSON, cookie `doobit_session`)

| Call | Who | Notes |
|---|---|---|
| `POST /api/signin {"code"}` | anyone with a live code | sets the cookie |
| `POST /api/signout` | signed in | ends the session on the server |
| `GET /api/me` | signed in | boards, canvases, league names |
| `POST /api/boards/<id>/target {"target"}` | board's owner | `league:...` or `canvas:<id>` (needs access) |
| `POST /api/boards/<id>/release` | board's owner | board becomes unclaimed, shows the default |
| `POST /api/canvases {"name"}` | signed in | max 20 owned per owner |
| `GET /api/canvases/<id>` | any role | |
| `PUT /api/canvases/<id>/frame {"f"}` | owner, editor | 384 hex chars |
| `DELETE /api/canvases/<id>` | owner | boards showing it fall back |
| `POST/GET /api/canvases/<id>/invites`, `DELETE .../invites/<iid>` | owner | max 20 live links |
| `GET /api/canvases/<id>/members`, `DELETE .../members/<id\|me>` | owner (anyone for `me`) | members shown by an opaque label |
| `POST /api/invites/redeem {"token"}` | anyone | creates an owner + cookie if the visitor has none |

A stranger probing canvas ids gets the same 404 as for a canvas that does not exist.

## Security model, in one place

* Cookie: `HttpOnly; Secure; SameSite=Strict; Path=/`, no `Domain`. 30 days, extended while used. Only a hash is stored.
* Writes need `Content-Type: application/json` (a cross-site HTML form cannot send it); a browser-supplied `Origin` must match
  the site's own host. Together with SameSite=Strict this blocks cross-site request forgery.
* The page: three static files, no inline script or style, nothing loaded from another site, strict CSP
  (`default-src 'none'; script-src 'self'; ...; frame-ancestors 'none'`). User text (canvas names) is only ever set as plain text.
* Rate limits (in memory, per Cloudflare-reported client address, IPv6 by /64): sign-in code requests 1 per board per 10 s
  and 20 per client per hour (300 per hour total); wrong codes 5 per client per 10 min and 30 per minute in total; invite
  redemption 30 per client per hour. Add a Cloudflare rate-limiting rule in front of `POST /api/signin` and
  `POST /api/invites/redeem` as a first line of defence.
* Honest limits of the design: the 6-colour, 8-symbol code is about 20.7 bits, safe only because it lives 60 s, exists
  only while someone presses BOOT, and guessing is rate limited. Whoever holds a link can join until it expires,
  runs out of uses, or is revoked: send links privately, use 1 use and a short expiry for a single person.
  Canvas contents are not secret (no account, anyone with access sees the picture); do not paint anything you could not
  show a stranger. Losing every board you own and every cookie means starting again with a new board.

## Operating it (on the Pi)

* `doobit-devices list` shows each board, what it shows, and whether it is claimed.
* `doobit-devices target <id> league:nba` and `doobit-devices revoke <id>` still work for admin.
* Env settings (drop-in `v2.conf`, see `devices/__init__.py`): `DOOBIT_SIGNIN_PER_IP_HOUR`, `DOOBIT_SIGNIN_PER_HOUR`,
  `DOOBIT_COOKIE_SECURE=0` (only for plain-http tests on your LAN; the cookie is otherwise HTTPS-only).
* Single worker: the rate limiters live in memory, so keep `gunicorn -w 1 --threads 4`. Moving to several workers
  means moving the limiters into the database or Cloudflare.
* Rollback: `./deploy_signin.sh --rollback` restores the previous code and keeps all data. Migrations are additive, so
  the previous release runs unchanged on the upgraded database.

## Not built yet (deliberately)

Per-canvas live push (boards poll about every 5 s, the `DOOBIT_MAX_POLL` cap in POLL_PROTOCOL.md), canvas history/undo, animated canvases, naming boards,
a recovery key for people who lose every board (not needed while you own a board), admin UI beyond `doobit-devices`.
