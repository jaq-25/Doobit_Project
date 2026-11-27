"""Sign-in, owners, sessions, canvases, invites, and the owner website's guard rails."""
import os
import re
import sqlite3
import unittest
from unittest import mock

import devices
from devices import canvases as canvases_module
from devices import codes, owners
from devices.store import MIGRATIONS, DeviceStore
from providers.registry import PROVIDERS
from tests.test_devices import Clock, FakeProvider, TempDb

JSON = {"Content-Type": "application/json"}
REVERSE = {value: key for key, value in codes.HEX.items()}


def decode_code(frame):
    """Read the code back off a frame the way a person reads the board."""
    out = ""
    for block in range(8):
        x, y = 2 * (block % 4), 4 * (block // 4)
        out += REVERSE[frame[(y * 8 + x) * 6:(y * 8 + x) * 6 + 6]]
    return out


class Site(TempDb):
    """The real app on a temporary database. Cookies are non-Secure so the test client sends them."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(PROVIDERS, {"fake": FakeProvider()})
        patcher.start()
        self.addCleanup(patcher.stop)
        import app as app_module
        self.app = app_module.app
        self.clock = Clock()
        self.state = devices.V2State(DeviceStore(self.path, self.clock), "league:fake", 1000, 1000,
                                     signin_per_ip=1000, signin_per_hour=1000, cookie_secure=False)
        self.state._signin_board = devices.SlidingWindow(1000, 1)       # tests ask for codes freely
        self.app.extensions["doobit_v2"] = self.state
        self.addCleanup(self.state.store.close)
        self.client = self.app.test_client()

    # ----- helpers -----

    def new_client(self, address=None):
        client = self.app.test_client()
        if address:
            client.environ_base["REMOTE_ADDR"] = address      # a different caller, for the rate limits
        return client

    def board(self):
        body = self.new_client().post("/v2/enroll", json={}).get_json()
        return body["id"], body["tok"]

    def frame(self, token, **headers):
        return self.new_client().get("/v2/frame", headers={"X-Doobit-Token": token, **headers})

    def code_for(self, token):
        resp = self.new_client().post("/v2/signin", headers={"X-Doobit-Token": token})
        self.assertEqual(resp.status_code, 202)
        return decode_code(self.frame(token).get_json()["f"])

    def api(self, client, method, path, body=None, **headers):
        kwargs = {"headers": {**JSON, **headers}}
        if body is not None:
            kwargs["json"] = body
        return getattr(client, method)("/api" + path, **kwargs)

    def sign_in(self, client=None, board=None):
        """A browser signs in with a fresh code from a (new or given) board. Returns (client, board_id)."""
        client = client or self.new_client()
        board_id, token = board or self.board()
        resp = self.api(client, "post", "/signin", {"code": self.code_for(token)})
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
        return client, board_id

    def make_canvas(self, client, name="Us"):
        resp = self.api(client, "post", "/canvases", {"name": name})
        self.assertEqual(resp.status_code, 201)
        return resp.get_json()["id"]

    def invite(self, client, cid, **body):
        resp = self.api(client, "post", f"/canvases/{cid}/invites", body or {"role": "viewer"})
        self.assertEqual(resp.status_code, 201, resp.get_data(as_text=True))
        return resp.get_json()

    def table(self, name):
        return self.raw(f"SELECT COUNT(*) FROM {name}")[0][0]


# =============================================================================
class CodeFormat(unittest.TestCase):
    def test_layout_is_four_blocks_across_two_down_each_two_by_four(self):
        frame = codes.render("RGBYCPRG")
        pixel = lambda x, y: frame[(y * 8 + x) * 6:(y * 8 + x) * 6 + 6]
        expected = ["R", "G", "B", "Y", "C", "M", "R", "G"]
        for block, symbol in enumerate(expected):
            for dx in range(2):
                for dy in range(4):
                    x, y = 2 * (block % 4) + dx, 4 * (block // 4) + dy
                    self.assertEqual(pixel(x, y), codes.HEX[symbol], (block, x, y))
        self.assertEqual(len(frame), 384)

    def test_new_codes_have_the_right_shape(self):
        for _ in range(50):
            self.assertRegex(codes.new_code(), r"^[RGBYCP]{8}$")

    def test_normalise_forgives_case_spaces_and_dashes_only(self):
        self.assertEqual(codes.normalise(" rgby-cmrg "), "RGBYCPRG")
        for bad in ("RGBYCPR", "RGBYCPRGG", "RGBYCPRX", "", None, 12345678, ["R"] * 8):
            self.assertIsNone(codes.normalise(bad), bad)

    def test_code_picture_has_its_own_etag_and_readable_brightness(self):
        a, b = codes.poll_for("RRRRRRRR"), codes.poll_for("GGGGGGGG")
        self.assertNotEqual(a.etag, b.etag)
        self.assertEqual(a.brightness, codes.CODE_BRIGHTNESS)
        self.assertLessEqual(codes.CODE_BRIGHTNESS, 45)


# =============================================================================
class SigninRequest(Site):
    def test_needs_a_known_token(self):
        self.assertEqual(self.client.post("/v2/signin").status_code, 401)
        self.assertEqual(self.client.post("/v2/signin", headers={"X-Doobit-Token": "0" * 64}).status_code, 401)

    def test_answers_202_with_the_lifetime(self):
        _, token = self.board()
        resp = self.client.post("/v2/signin", headers={"X-Doobit-Token": token})
        self.assertEqual(resp.status_code, 202)
        self.assertEqual(resp.get_json(), {"v": 1, "ttl": 60})
        self.assertEqual(resp.headers["Cache-Control"], "no-store")

    def test_the_board_then_shows_the_code_as_an_ordinary_frame(self):
        _, token = self.board()
        before = self.frame(token)
        self.client.post("/v2/signin", headers={"X-Doobit-Token": token})
        shown = self.frame(token)
        body = shown.get_json()
        self.assertEqual(shown.status_code, 200)
        self.assertEqual(body["b"], codes.CODE_BRIGHTNESS)
        self.assertEqual(body["poll"], codes.CODE_POLL)
        self.assertRegex(decode_code(body["f"]), r"^[RGBYCP]{8}$")
        self.assertNotEqual(shown.headers["ETag"], before.headers["ETag"])

    def test_a_board_that_sends_its_old_etag_still_gets_the_code(self):
        _, token = self.board()
        old = self.frame(token).headers["ETag"]
        self.client.post("/v2/signin", headers={"X-Doobit-Token": token})
        self.assertEqual(self.frame(token, **{"If-None-Match": old}).status_code, 200)

    def test_polling_the_unchanged_code_costs_a_304(self):
        _, token = self.board()
        self.client.post("/v2/signin", headers={"X-Doobit-Token": token})
        etag = self.frame(token).headers["ETag"]
        self.assertEqual(self.frame(token, **{"If-None-Match": etag}).status_code, 304)

    def test_the_code_expires_and_the_board_goes_back_to_its_normal_picture(self):
        _, token = self.board()
        normal = self.frame(token).headers["ETag"]
        self.client.post("/v2/signin", headers={"X-Doobit-Token": token})
        self.clock.now += codes.CODE_TTL + 1
        after = self.frame(token)
        self.assertEqual(after.headers["ETag"], normal)

    def test_each_board_gets_its_own_code(self):
        a, b = self.board(), self.board()
        self.assertEqual(len({self.code_for(a[1]), self.code_for(b[1])}), 2)

    def test_two_boards_can_never_show_the_same_live_code(self):
        _, a = self.board()
        _, b = self.board()
        self.code_for(a)
        taken = self.state.owners.active_code(self.state.store.authenticate(a))
        draws = iter([taken, taken, "GGGGGGGG" if taken != "GGGGGGGG" else "BBBBBBBB"])
        with mock.patch.object(codes, "new_code", lambda: next(draws)):
            fresh = self.state.owners.start_code(self.state.store.authenticate(b))
        self.assertNotEqual(fresh, taken)

    def test_asking_again_replaces_the_old_code(self):
        _, token = self.board()
        device = self.state.store.authenticate(token)
        first = self.state.owners.start_code(device)
        second = self.state.owners.start_code(device)
        self.assertEqual(self.table("signin_codes"), 1)
        self.assertEqual(self.state.owners.active_code(device), second)
        self.assertIsNotNone(first)

    def test_a_board_cannot_ask_twice_within_ten_seconds(self):
        self.state._signin_board = devices.SlidingWindow(1, 10)
        _, token = self.board()
        headers = {"X-Doobit-Token": token}
        self.assertEqual(self.client.post("/v2/signin", headers=headers).status_code, 202)
        again = self.client.post("/v2/signin", headers=headers)
        self.assertEqual(again.status_code, 429)
        self.assertIn("Retry-After", again.headers)
        _, other = self.board()
        self.assertEqual(self.client.post("/v2/signin", headers={"X-Doobit-Token": other}).status_code, 202)

    def test_the_whole_server_has_a_sign_in_request_budget(self):
        self.state._signin_total = devices.SlidingWindow(2, 3600)
        tokens = [self.board()[1] for _ in range(3)]
        codes_ = [self.client.post("/v2/signin", headers={"X-Doobit-Token": t}).status_code for t in tokens]
        self.assertEqual(codes_, [202, 202, 429])

    def test_a_revoked_board_cannot_sign_in(self):
        board_id, token = self.board()
        self.state.store.revoke(board_id)
        self.assertEqual(self.client.post("/v2/signin", headers={"X-Doobit-Token": token}).status_code, 401)


# =============================================================================
class SigninWebsite(Site):
    def test_the_right_code_signs_in_and_claims_the_board(self):
        client, board_id = self.sign_in()
        me = self.api(client, "get", "/me").get_json()
        self.assertEqual([b["id"] for b in me["boards"]], [board_id])
        self.assertIn("fake", me["leagues"])

    def test_the_cookie_is_httponly_samesite_strict_and_secure_by_default(self):
        self.state.cookie_secure = True
        _, token = self.board()
        resp = self.api(self.new_client(), "post", "/signin", {"code": self.code_for(token)})
        cookie = resp.headers["Set-Cookie"]
        for part in ("HttpOnly", "SameSite=Strict", "Secure", "Path=/"):
            self.assertIn(part, cookie)
        self.assertNotIn("Domain", cookie)

    def test_the_session_secret_is_not_stored_only_its_hash(self):
        client, _ = self.sign_in()
        value = client.get_cookie("doobit_session").value
        stored = self.raw("SELECT token_hash FROM sessions")[0][0]
        self.assertRegex(value, r"^[0-9a-f]{64}$")
        self.assertNotEqual(stored, value)
        self.assertEqual(stored, devices.store.hash_token(value))

    def test_a_code_works_once_only(self):
        _, token = self.board()
        code = self.code_for(token)
        self.assertEqual(self.api(self.new_client(), "post", "/signin", {"code": code}).status_code, 200)
        self.assertEqual(self.api(self.new_client(), "post", "/signin", {"code": code}).status_code, 401)

    def test_a_code_stops_working_after_a_minute(self):
        _, token = self.board()
        code = self.code_for(token)
        self.clock.now += codes.CODE_TTL + 1
        self.assertEqual(self.api(self.new_client(), "post", "/signin", {"code": code}).status_code, 401)

    def test_signing_in_returns_the_board_to_its_normal_picture(self):
        _, token = self.board()
        welcome = self.frame(token).headers["ETag"]          # nobody owns it yet: the welcome picture
        code = self.code_for(token)
        shown = self.frame(token).headers["ETag"]
        self.assertNotEqual(shown, welcome)                  # the code is on the board
        self.api(self.new_client(), "post", "/signin", {"code": code})
        after = self.frame(token).headers["ETag"]
        self.assertNotEqual(after, shown)                    # the code is gone
        self.assertNotEqual(after, welcome)                  # an owned board shows its own target

    def test_a_wrong_code_and_a_malformed_code_are_refused_without_a_cookie(self):
        real = self.code_for(self.board()[1])
        wrong = "".join("G" if ch != "G" else "B" for ch in real)     # differs from the real code in every block
        refused = self.api(self.new_client(), "post", "/signin", {"code": wrong})
        self.assertEqual(refused.status_code, 401)
        self.assertNotIn("Set-Cookie", refused.headers)
        bad = self.api(self.new_client(), "post", "/signin", {"code": "hello"})
        self.assertEqual(bad.status_code, 400)
        self.assertNotIn("Set-Cookie", bad.headers)
        self.assertEqual(self.api(self.new_client(), "post", "/signin", {}).status_code, 400)
    def test_five_wrong_tries_lock_that_client_out_for_a_while(self):
        self.code_for(self.board()[1])
        client = self.new_client("10.1.1.1")
        codes_ = [self.api(client, "post", "/signin", {"code": "nope"}).status_code for _ in range(6)]
        self.assertEqual(codes_, [400] * 5 + [429])
        locked = self.api(client, "post", "/signin", {"code": "nope"})
        self.assertIn("Retry-After", locked.headers)

    def test_even_the_right_code_is_refused_while_locked_out(self):
        _, token = self.board()
        code = self.code_for(token)
        client = self.new_client("10.1.1.1")
        for _ in range(5):
            self.api(client, "post", "/signin", {"code": "nope"})
        self.assertEqual(self.api(client, "post", "/signin", {"code": code}).status_code, 429)
        self.assertEqual(self.api(self.new_client("10.9.9.9"), "post", "/signin", {"code": code}).status_code, 200)

    def test_a_flood_of_wrong_codes_from_many_clients_hits_the_global_limit(self):
        _, token = self.board()
        code = self.code_for(token)
        state = self.state
        for i in range(devices.CODE_FAILS_TOTAL):
            state.code_failed(f"10.0.0.{i}")
        self.assertEqual(self.api(self.new_client(), "post", "/signin", {"code": code}).status_code, 429)

    def test_successful_sign_ins_do_not_use_up_the_failure_budget(self):
        client = self.new_client()
        for _ in range(7):
            self.sign_in(client)
        self.assertEqual(self.api(client, "get", "/me").status_code, 200)

    def test_a_second_board_joins_the_same_owner_when_already_signed_in(self):
        client, first = self.sign_in()
        _, second = self.sign_in(client)
        ids = {b["id"] for b in self.api(client, "get", "/me").get_json()["boards"]}
        self.assertEqual(ids, {first, second})
        self.assertEqual(self.table("owners"), 1)

    def test_a_signed_in_browser_stays_the_same_owner_when_re_entering_an_owned_board(self):
        client, _ = self.sign_in()
        before = client.get_cookie("doobit_session").value
        _, token = self.board()
        self.sign_in(client, board=("x", token))
        self.assertEqual(client.get_cookie("doobit_session").value, before)

    def test_pressing_BOOT_on_an_owned_board_signs_a_new_browser_in_as_its_owner(self):
        """Nothing to recover: whoever holds the board can always get back in."""
        _, board_id = self.sign_in()
        token_hash = self.raw("SELECT token_hash FROM devices WHERE public_id = ?", board_id)[0][0]
        code = self.state.owners.start_code(self.state.store.by_hash(token_hash))
        other = self.new_client()
        self.assertEqual(self.api(other, "post", "/signin", {"code": code}).status_code, 200)
        self.assertEqual([b["id"] for b in self.api(other, "get", "/me").get_json()["boards"]], [board_id])
        self.assertEqual(self.table("owners"), 1)
    def test_entering_someone_elses_board_switches_you_to_them_not_the_other_way(self):
        _, alice_board = self.sign_in()
        bob, bob_board = self.sign_in()
        token_hash = self.raw("SELECT token_hash FROM devices WHERE public_id = ?", alice_board)[0][0]
        code = self.state.owners.start_code(self.state.store.by_hash(token_hash))
        self.api(bob, "post", "/signin", {"code": code})
        boards = {b["id"] for b in self.api(bob, "get", "/me").get_json()["boards"]}
        self.assertEqual(boards, {alice_board})
        self.assertNotIn(bob_board, boards)
    def test_signed_out_requests_are_401(self):
        for path in ("/me",):
            self.assertEqual(self.client.get("/api" + path).status_code, 401)
        self.assertEqual(self.api(self.client, "post", "/canvases", {"name": "x"}).status_code, 401)

    def test_sign_out_ends_the_session_on_the_server(self):
        client, _ = self.sign_in()
        cookie = client.get_cookie("doobit_session").value
        self.assertEqual(self.api(client, "post", "/signout").status_code, 204)
        client.set_cookie("doobit_session", cookie)
        self.assertEqual(self.api(client, "get", "/me").status_code, 401)

    def test_sessions_expire_after_thirty_days_of_silence(self):
        client, _ = self.sign_in()
        self.clock.now += owners.SESSION_TTL + 5
        self.assertEqual(self.api(client, "get", "/me").status_code, 401)

    def test_using_a_session_keeps_it_alive(self):
        client, _ = self.sign_in()
        for _ in range(3):
            self.clock.now += owners.SESSION_TTL - 86400
            self.assertEqual(self.api(client, "get", "/me").status_code, 200)

    def test_a_garbage_cookie_is_just_signed_out(self):
        client = self.new_client()
        client.set_cookie("doobit_session", "x" * 64)
        self.assertEqual(self.api(client, "get", "/me").status_code, 401)

    def test_at_most_ten_sessions_are_kept_per_owner(self):
        client, _ = self.sign_in()
        owner = self.raw("SELECT id FROM owners")[0][0]
        for _ in range(15):
            self.state.owners.start_session(owner)
        self.assertEqual(self.table("sessions"), owners.MAX_SESSIONS)

    def test_the_board_cap_is_enforced_and_keeps_the_code(self):
        client, _ = self.sign_in()
        with mock.patch.object(owners, "MAX_BOARDS", 1):
            _, token = self.board()
            code = self.code_for(token)
            self.assertEqual(self.api(client, "post", "/signin", {"code": code}).status_code, 409)
        self.assertEqual(self.api(client, "post", "/signin", {"code": code}).status_code, 200)


# =============================================================================
class Boards(Site):
    def test_an_owner_can_point_a_board_at_a_league_and_the_board_follows(self):
        client, board_id = self.sign_in()
        _, token = self.board()
        resp = self.api(client, "post", f"/boards/{board_id}/target", {"target": "league:fake:Other"})
        self.assertEqual(resp.status_code, 200)
        me = self.api(client, "get", "/me").get_json()
        self.assertEqual(me["boards"][0]["target"], "league:fake:Other")

    def test_bad_targets_are_refused(self):
        client, board_id = self.sign_in()
        for target in ("league:nope", "banana", "", "x" * 200, 5, None, "league:fake\n", "canvas:short"):
            resp = self.api(client, "post", f"/boards/{board_id}/target", {"target": target})
            self.assertEqual(resp.status_code, 400, repr(target))

    def test_someone_elses_board_looks_like_no_board(self):
        alice, alice_board = self.sign_in()
        bob, _ = self.sign_in()
        resp = self.api(bob, "post", f"/boards/{alice_board}/target", {"target": "league:fake"})
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(self.api(bob, "post", f"/boards/{alice_board}/release").status_code, 404)

    def test_releasing_a_board_makes_it_unclaimed_again_with_the_default_target(self):
        client, board_id = self.sign_in()
        self.api(client, "post", f"/boards/{board_id}/target", {"target": "league:fake:Other"})
        self.assertEqual(self.api(client, "post", f"/boards/{board_id}/release").status_code, 204)
        self.assertEqual(self.api(client, "get", "/me").get_json()["boards"], [])
        row = self.raw("SELECT owner_id, target FROM devices WHERE public_id = ?", board_id)[0]
        self.assertEqual((row[0], row[1]), (None, "league:fake"))


# =============================================================================
class Canvases(Site):
    def test_create_list_open(self):
        client, _ = self.sign_in()
        cid = self.make_canvas(client, "  Our   wall ")
        listed = self.api(client, "get", "/me").get_json()["canvases"]
        self.assertEqual([(c["id"], c["name"], c["role"]) for c in listed], [(cid, "Our wall", "owner")])
        opened = self.api(client, "get", f"/canvases/{cid}").get_json()
        self.assertEqual(opened["frame"], "000000" * 64)
        self.assertEqual(opened["role"], "owner")
        self.assertRegex(cid, r"^[a-z2-7]{10}$")

    def test_names_are_validated_and_returned_as_plain_text(self):
        client, _ = self.sign_in()
        for bad in ("", "   ", "x" * 41, "a\x07b", None, 7):
            self.assertEqual(self.api(client, "post", "/canvases", {"name": bad}).status_code, 400, repr(bad))
        cid = self.make_canvas(client, "<img src=x onerror=alert(1)>")
        self.assertEqual(self.api(client, "get", f"/canvases/{cid}").get_json()["name"], "<img src=x onerror=alert(1)>")

    def test_a_stranger_cannot_see_a_canvas_or_tell_it_exists(self):
        alice, _ = self.sign_in()
        cid = self.make_canvas(alice)
        bob, _ = self.sign_in()
        self.assertEqual(self.api(bob, "get", f"/canvases/{cid}").status_code, 404)
        self.assertEqual(self.api(bob, "get", "/canvases/aaaaaaaaaa").status_code, 404)

    def test_publishing_validates_the_frame(self):
        client, _ = self.sign_in()
        cid = self.make_canvas(client)
        for bad in ("00" * 10, "zz" * 192, None, 5, "ff" * 193):
            self.assertEqual(self.api(client, "put", f"/canvases/{cid}/frame", {"f": bad}).status_code, 400, repr(bad))
        ok = self.api(client, "put", f"/canvases/{cid}/frame", {"f": "FF0000" * 64})
        self.assertEqual(ok.get_json()["version"], 2)
        self.assertEqual(self.api(client, "get", f"/canvases/{cid}").get_json()["frame"], "ff0000" * 64)

    def test_the_canvas_limit_per_owner(self):
        client, _ = self.sign_in()
        with mock.patch.object(canvases_module, "MAX_CANVASES", 2):
            self.make_canvas(client)
            self.make_canvas(client)
            self.assertEqual(self.api(client, "post", "/canvases", {"name": "third"}).status_code, 409)

    def test_a_board_pointed_at_a_canvas_shows_it_and_follows_edits(self):
        client, board_id = self.sign_in(board=None)
        board_id, token = self.board()
        client, _ = self.sign_in(client, board=(board_id, token))
        cid = self.make_canvas(client)
        self.assertEqual(self.api(client, "post", f"/boards/{board_id}/target", {"target": f"canvas:{cid}"}).status_code, 200)
        first = self.frame(token)
        self.assertEqual(first.get_json()["f"], "000000" * 64)
        self.assertEqual(first.get_json()["poll"], 5)   # canvas wants 10, capped to max_poll
        self.api(client, "put", f"/canvases/{cid}/frame", {"f": "00ff00" * 64})
        second = self.frame(token, **{"If-None-Match": first.headers["ETag"]})
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.get_json()["f"], "00ff00" * 64)
        self.assertEqual(self.frame(token, **{"If-None-Match": second.headers["ETag"]}).status_code, 304)

    def test_you_cannot_point_a_board_at_a_canvas_you_have_no_access_to(self):
        alice, _ = self.sign_in()
        cid = self.make_canvas(alice)
        bob, bob_board = self.sign_in()
        resp = self.api(bob, "post", f"/boards/{bob_board}/target", {"target": f"canvas:{cid}"})
        self.assertEqual(resp.status_code, 403)

    def test_deleting_a_canvas_sends_its_boards_back_to_the_fallback(self):
        board_id, token = self.board()
        client, _ = self.sign_in(board=(board_id, token))
        cid = self.make_canvas(client)
        self.api(client, "post", f"/boards/{board_id}/target", {"target": f"canvas:{cid}"})
        self.assertEqual(self.api(client, "delete", f"/canvases/{cid}").status_code, 204)
        resp = self.frame(token)
        self.assertEqual(resp.status_code, 200)
        self.assertNotEqual(resp.get_json()["f"], "000000" * 64)    # the fake league's picture
        self.assertEqual(self.table("canvases"), 0)

    def test_an_unclaimed_board_never_shows_a_canvas(self):
        client, _ = self.sign_in()
        cid = self.make_canvas(client)
        board_id, token = self.board()
        self.state.store.set_target(board_id, f"canvas:{cid}")
        self.assertNotEqual(self.frame(token).get_json()["f"], "000000" * 64)

    def test_only_the_owner_can_delete(self):
        alice, _ = self.sign_in()
        cid = self.make_canvas(alice)
        bob, _ = self.sign_in()
        link = self.invite(alice, cid, role="editor")
        self.api(bob, "post", "/invites/redeem", {"token": link["token"]})
        self.assertEqual(self.api(bob, "delete", f"/canvases/{cid}").status_code, 404)
        self.assertEqual(self.table("canvases"), 1)


# =============================================================================
class Sharing(Site):
    def setUp(self):
        super().setUp()
        self.alice, self.alice_board = self.sign_in()
        self.cid = self.make_canvas(self.alice, "Us")

    def test_the_link_secret_is_32_hex_shown_once_and_stored_hashed(self):
        link = self.invite(self.alice, self.cid, role="viewer")
        self.assertRegex(link["token"], r"^[0-9a-f]{32}$")
        self.assertRegex(link["id"], r"^[a-z2-7]{8}$")
        self.assertEqual(self.table("invites"), 1)
        self.assertNotEqual(self.raw("SELECT token_hash FROM invites")[0][0], link["token"])
        listed = self.api(self.alice, "get", f"/canvases/{self.cid}/invites").get_json()["invites"]
        self.assertNotIn("token", listed[0])
        self.assertEqual(listed[0]["id"], link["id"])

    def test_invite_options_are_validated(self):
        for body in ({"role": "owner"}, {"role": "viewer", "hours": 0}, {"role": "viewer", "hours": 721},
                     {"role": "viewer", "uses": 0}, {"role": "viewer", "uses": 51}, {"role": "viewer", "uses": "5"},
                     {"role": "viewer", "uses": True}, {}):
            resp = self.api(self.alice, "post", f"/canvases/{self.cid}/invites", body)
            self.assertEqual(resp.status_code, 400, body)

    def test_a_new_visitor_with_no_board_gets_an_identity_and_joins(self):
        link = self.invite(self.alice, self.cid, role="viewer")
        visitor = self.new_client()
        resp = self.api(visitor, "post", "/invites/redeem", {"token": link["token"]})
        self.assertEqual(resp.get_json(), {"canvas": self.cid, "role": "viewer"})
        self.assertIn("doobit_session", resp.headers["Set-Cookie"])
        me = self.api(visitor, "get", "/me").get_json()
        self.assertEqual([(c["id"], c["role"]) for c in me["canvases"]], [(self.cid, "viewer")])
        self.assertEqual(me["boards"], [])

    def test_a_signed_in_person_keeps_their_session_when_joining(self):
        bob, _ = self.sign_in()
        before = bob.get_cookie("doobit_session").value
        link = self.invite(self.alice, self.cid, role="editor")
        resp = self.api(bob, "post", "/invites/redeem", {"token": link["token"]})
        self.assertNotIn("Set-Cookie", resp.headers)
        self.assertEqual(bob.get_cookie("doobit_session").value, before)

    def test_viewers_can_read_and_show_it_but_not_paint(self):
        link = self.invite(self.alice, self.cid, role="viewer")
        bob, bob_board = self.sign_in()
        self.api(bob, "post", "/invites/redeem", {"token": link["token"]})
        self.assertEqual(self.api(bob, "get", f"/canvases/{self.cid}").status_code, 200)
        self.assertEqual(self.api(bob, "put", f"/canvases/{self.cid}/frame", {"f": "ff0000" * 64}).status_code, 404)
        self.assertEqual(self.api(bob, "post", f"/boards/{bob_board}/target", {"target": f"canvas:{self.cid}"}).status_code, 200)
        self.assertEqual(self.api(bob, "post", f"/canvases/{self.cid}/invites", {"role": "viewer"}).status_code, 404)
        self.assertEqual(self.api(bob, "get", f"/canvases/{self.cid}/members").status_code, 404)

    def test_editors_can_paint_and_the_owner_sees_it(self):
        link = self.invite(self.alice, self.cid, role="editor")
        bob, _ = self.sign_in()
        self.api(bob, "post", "/invites/redeem", {"token": link["token"]})
        self.assertEqual(self.api(bob, "put", f"/canvases/{self.cid}/frame", {"f": "0000ff" * 64}).status_code, 200)
        self.assertEqual(self.api(self.alice, "get", f"/canvases/{self.cid}").get_json()["frame"], "0000ff" * 64)

    def test_the_partner_story_end_to_end(self):
        """Alice paints; Bob (long distance) joins by link; his board shows her picture."""
        link = self.invite(self.alice, self.cid, role="viewer")
        bob_board, bob_token = self.board()
        bob = self.new_client()
        self.api(bob, "post", "/invites/redeem", {"token": link["token"]})
        self.sign_in(bob, board=(bob_board, bob_token))
        self.api(bob, "post", f"/boards/{bob_board}/target", {"target": f"canvas:{self.cid}"})
        self.api(self.alice, "put", f"/canvases/{self.cid}/frame", {"f": "ff69b4" * 64})
        self.assertEqual(self.frame(bob_token).get_json()["f"], "ff69b4" * 64)
        self.assertEqual(self.table("owners"), 2)

    def test_a_single_use_link_works_for_one_person_only(self):
        link = self.invite(self.alice, self.cid, role="viewer", uses=1)
        self.assertEqual(self.api(self.new_client(), "post", "/invites/redeem", {"token": link["token"]}).status_code, 200)
        before = self.table("owners")
        self.assertEqual(self.api(self.new_client(), "post", "/invites/redeem", {"token": link["token"]}).status_code, 404)
        self.assertEqual(self.table("owners"), before)     # the refused visitor left nothing behind

    def test_a_link_with_five_uses_admits_five(self):
        link = self.invite(self.alice, self.cid, role="viewer", uses=5)
        results = [self.api(self.new_client(), "post", "/invites/redeem", {"token": link["token"]}).status_code for _ in range(6)]
        self.assertEqual(results, [200] * 5 + [404])

    def test_rejoining_with_the_same_link_costs_no_extra_use(self):
        link = self.invite(self.alice, self.cid, role="viewer", uses=1)
        bob = self.new_client()
        self.assertEqual(self.api(bob, "post", "/invites/redeem", {"token": link["token"]}).status_code, 200)
        self.assertEqual(self.api(bob, "post", "/invites/redeem", {"token": link["token"]}).status_code, 200)
        self.assertEqual(self.raw("SELECT uses FROM invites")[0][0], 1)

    def test_the_owner_opening_their_own_link_changes_nothing(self):
        link = self.invite(self.alice, self.cid, role="editor")
        resp = self.api(self.alice, "post", "/invites/redeem", {"token": link["token"]})
        self.assertEqual(resp.get_json()["role"], "owner")
        self.assertEqual(self.table("canvas_members"), 0)
        self.assertEqual(self.raw("SELECT uses FROM invites")[0][0], 0)

    def test_an_editor_link_upgrades_a_viewer_but_a_viewer_link_never_downgrades(self):
        view = self.invite(self.alice, self.cid, role="viewer")
        edit = self.invite(self.alice, self.cid, role="editor")
        bob = self.new_client()
        self.api(bob, "post", "/invites/redeem", {"token": view["token"]})
        self.assertEqual(self.api(bob, "post", "/invites/redeem", {"token": edit["token"]}).get_json()["role"], "editor")
        self.assertEqual(self.api(bob, "post", "/invites/redeem", {"token": view["token"]}).get_json()["role"], "editor")

    def test_links_expire(self):
        link = self.invite(self.alice, self.cid, role="viewer", hours=1)
        self.clock.now += 3601
        self.assertEqual(self.api(self.new_client(), "post", "/invites/redeem", {"token": link["token"]}).status_code, 404)
        self.assertEqual(self.api(self.alice, "get", f"/canvases/{self.cid}/invites").get_json()["invites"], [])

    def test_revoking_a_link_kills_it_immediately(self):
        link = self.invite(self.alice, self.cid, role="viewer", uses=5)
        self.assertEqual(self.api(self.alice, "delete", f"/canvases/{self.cid}/invites/{link['id']}").status_code, 204)
        self.assertEqual(self.api(self.new_client(), "post", "/invites/redeem", {"token": link["token"]}).status_code, 404)
        self.assertEqual(self.api(self.alice, "delete", f"/canvases/{self.cid}/invites/{link['id']}").status_code, 404)

    def test_garbage_tokens_are_refused_quietly(self):
        for token in ("", "short", "g" * 32, None, 5, "0" * 32):
            self.assertEqual(self.api(self.new_client(), "post", "/invites/redeem", {"token": token}).status_code, 404, repr(token))
        self.assertEqual(self.table("owners"), 1)

    def test_removing_a_member_stops_their_board_showing_the_canvas_on_its_next_poll(self):
        link = self.invite(self.alice, self.cid, role="viewer")
        bob_board, bob_token = self.board()
        bob, _ = self.sign_in(board=(bob_board, bob_token))
        self.api(bob, "post", "/invites/redeem", {"token": link["token"]})
        self.api(self.alice, "put", f"/canvases/{self.cid}/frame", {"f": "ff69b4" * 64})
        self.api(bob, "post", f"/boards/{bob_board}/target", {"target": f"canvas:{self.cid}"})
        self.assertEqual(self.frame(bob_token).get_json()["f"], "ff69b4" * 64)
        member = self.api(self.alice, "get", f"/canvases/{self.cid}/members").get_json()["members"][0]
        self.assertEqual(self.api(self.alice, "delete", f"/canvases/{self.cid}/members/{member['id']}").status_code, 204)
        self.assertNotEqual(self.frame(bob_token).get_json()["f"], "ff69b4" * 64)
        self.assertEqual(self.api(bob, "get", f"/canvases/{self.cid}").status_code, 404)

    def test_a_member_can_leave_and_a_stranger_cannot_remove_people(self):
        link = self.invite(self.alice, self.cid, role="editor")
        bob, _ = self.sign_in()
        self.api(bob, "post", "/invites/redeem", {"token": link["token"]})
        carol, _ = self.sign_in()
        member = self.api(self.alice, "get", f"/canvases/{self.cid}/members").get_json()["members"][0]
        self.assertEqual(self.api(carol, "delete", f"/canvases/{self.cid}/members/{member['id']}").status_code, 404)
        self.assertEqual(self.api(bob, "delete", f"/canvases/{self.cid}/members/me").status_code, 204)
        self.assertEqual(self.api(bob, "get", f"/canvases/{self.cid}").status_code, 404)

    def test_members_are_listed_by_an_opaque_label_only(self):
        link = self.invite(self.alice, self.cid, role="viewer")
        self.api(self.new_client(), "post", "/invites/redeem", {"token": link["token"]})
        member = self.api(self.alice, "get", f"/canvases/{self.cid}/members").get_json()["members"][0]
        self.assertEqual(set(member), {"id", "role", "joined_at"})
        self.assertRegex(member["id"], r"^[a-z2-7]{8}$")

    def test_a_full_canvas_refuses_new_members_without_burning_the_link(self):
        link = self.invite(self.alice, self.cid, role="viewer", uses=5)
        with mock.patch.object(canvases_module, "MAX_MEMBERS", 1):
            self.assertEqual(self.api(self.new_client(), "post", "/invites/redeem", {"token": link["token"]}).status_code, 200)
            before = self.table("owners")
            self.assertEqual(self.api(self.new_client(), "post", "/invites/redeem", {"token": link["token"]}).status_code, 409)
            self.assertEqual(self.table("owners"), before)

    def test_the_live_invite_limit(self):
        with mock.patch.object(canvases_module, "MAX_INVITES", 2):
            self.invite(self.alice, self.cid, role="viewer")
            self.invite(self.alice, self.cid, role="viewer")
            self.assertEqual(self.api(self.alice, "post", f"/canvases/{self.cid}/invites", {"role": "viewer"}).status_code, 409)

    def test_redeeming_is_rate_limited_per_client(self):
        self.state._redeem = devices.SlidingWindow(3, 3600)
        client = self.new_client()
        codes_ = [self.api(client, "post", "/invites/redeem", {"token": "0" * 32}).status_code for _ in range(4)]
        self.assertEqual(codes_, [404, 404, 404, 429])

    def test_deleting_a_canvas_removes_its_invites_and_members(self):
        link = self.invite(self.alice, self.cid, role="viewer")
        self.api(self.new_client(), "post", "/invites/redeem", {"token": link["token"]})
        self.api(self.alice, "delete", f"/canvases/{self.cid}")
        self.assertEqual((self.table("invites"), self.table("canvas_members")), (0, 0))


# =============================================================================
class WriteGuards(Site):
    def test_writes_must_be_json(self):
        client, _ = self.sign_in()
        for ctype in (None, "text/plain", "application/x-www-form-urlencoded", "multipart/form-data"):
            headers = {"Content-Type": ctype} if ctype else {}
            resp = client.post("/api/canvases", data='{"name":"x"}', headers=headers)
            self.assertEqual(resp.status_code, 415, ctype)
        self.assertEqual(self.table("canvases"), 0)

    def test_a_cross_site_origin_is_refused_even_with_the_cookie(self):
        client, _ = self.sign_in()
        resp = self.api(client, "post", "/canvases", {"name": "x"}, Origin="https://evil.example")
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(self.table("canvases"), 0)

    def test_the_sites_own_origin_is_accepted(self):
        client, _ = self.sign_in()
        resp = self.api(client, "post", "/canvases", {"name": "x"}, Origin="http://localhost")
        self.assertEqual(resp.status_code, 201)

    def test_origin_is_checked_on_sign_in_too(self):
        _, token = self.board()
        resp = self.api(self.new_client(), "post", "/signin", {"code": self.code_for(token)}, Origin="https://evil.example")
        self.assertEqual(resp.status_code, 403)

    def test_huge_bodies_are_refused(self):
        client, _ = self.sign_in()
        self.assertEqual(client.post("/api/canvases", data="x" * 5000, headers=JSON).status_code, 413)

    def test_api_answers_are_never_cached(self):
        client, _ = self.sign_in()
        self.assertEqual(client.get("/api/me").headers["Cache-Control"], "no-store")
        self.assertEqual(client.get("/api/me").headers["X-Content-Type-Options"], "nosniff")

    def test_the_session_cookie_is_not_accepted_as_a_board_token_or_the_reverse(self):
        client, _ = self.sign_in()
        cookie = client.get_cookie("doobit_session").value
        self.assertEqual(self.new_client().get("/v2/frame", headers={"X-Doobit-Token": cookie}).status_code, 401)
        _, token = self.board()
        other = self.new_client()
        other.set_cookie("doobit_session", token)
        self.assertEqual(other.get("/api/me").status_code, 401)


# =============================================================================
class Website(Site):
    def test_the_page_and_its_two_assets_are_served_with_a_strict_csp(self):
        for path in ("/app/", "/app/app.js", "/app/app.css"):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, path)
            self.assertIn("script-src 'self'", resp.headers["Content-Security-Policy"])
            self.assertIn("default-src 'none'", resp.headers["Content-Security-Policy"])
            self.assertEqual(resp.headers["Cache-Control"], "no-cache")
            self.assertEqual(resp.headers["Referrer-Policy"], "no-referrer")
            resp.close()

    def test_nothing_else_under_app_is_served(self):
        for path in ("/app/nope", "/app/../app.py", "/app/%2e%2e/app.py", "/app/store.py"):
            self.assertEqual(self.client.get(path).status_code, 404, path)

    def test_the_page_has_no_inline_script_style_or_event_handlers(self):
        resp = self.client.get("/app/")
        html = resp.get_data(as_text=True)
        resp.close()
        self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)")
        self.assertNotRegex(html, r"<style")
        self.assertNotRegex(html, r"\son[a-z]+\s*=")
        self.assertNotRegex(html, r"https?://")

    def test_the_script_never_writes_html_from_data(self):
        resp = self.client.get("/app/app.js")
        js = resp.get_data(as_text=True)
        resp.close()
        for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            self.assertNotIn(banned, js)

    def test_the_root_shows_the_landing_page(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"doobit-landing-v1", resp.data)

    def test_the_v1_routes_are_untouched(self):
        self.assertEqual(self.client.get("/v1/leagues").status_code, 200)
        self.assertEqual(self.client.get("/v1/fake/frame").status_code, 200)


# =============================================================================
class Housekeeping(Site):
    def test_prune_removes_dead_sessions_codes_and_old_invites_but_keeps_live_things(self):
        client, _ = self.sign_in()
        cid = self.make_canvas(client)
        self.invite(client, cid, role="viewer", hours=1)
        _, token = self.board()
        self.code_for(token)
        self.clock.now += 3 * 86400
        self.state.store.prune()
        self.assertEqual(self.table("signin_codes"), 0)
        self.assertEqual((self.table("sessions"), self.table("owners"), self.table("canvases")), (1, 1, 1))
        self.clock.now += owners.SESSION_TTL
        self.state.store.prune()
        self.assertEqual(self.table("invites"), 0)
        self.assertEqual(self.table("sessions"), 0)
        self.assertEqual(self.table("owners"), 1)      # still owns a board and a canvas: kept

    def test_an_abandoned_owner_with_nothing_is_swept(self):
        self.state.owners.create_owner()
        self.clock.now += 31 * 86400
        self.state.store.prune()
        self.assertEqual(self.table("owners"), 0)


class Migrations(TempDb):
    def test_a_registration_only_database_upgrades_in_place_keeping_its_boards(self):
        conn = sqlite3.connect(self.path)
        for statement in MIGRATIONS[0]:
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 1")
        conn.execute("INSERT INTO devices (token_hash, public_id, target, created_at, last_seen)"
                     " VALUES ('h', 'abcdefgh', 'league:afl', 1, 1)")
        conn.commit()
        conn.close()
        store = DeviceStore(self.path, Clock())
        self.addCleanup(store.close)
        self.assertEqual(store.count(), 1)
        self.assertEqual(self.raw("PRAGMA user_version")[0][0], len(MIGRATIONS))
        tables = {r[0] for r in self.raw("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertTrue({"owners", "sessions", "signin_codes", "canvases", "canvas_members", "invites"} <= tables)

    def test_an_older_release_still_opens_a_newer_database(self):
        store = DeviceStore(self.path, Clock())
        store.count()
        store.close()
        with mock.patch("devices.store.MIGRATIONS", MIGRATIONS[:1]):
            older = DeviceStore(self.path, Clock())
            self.addCleanup(older.close)
            self.assertEqual(older.count(), 0)
        self.assertEqual(self.raw("PRAGMA user_version")[0][0], len(MIGRATIONS))


if __name__ == "__main__":
    unittest.main()
