"""Retired endpoints. The old /afl/matchup family (firmware before the v1/v2 poll protocols) answers 410 Gone.

A request hook on the API blueprint, so it needs no change to the route table: the old route is simply never reached.
Boards that still call it keep their last picture (firmware ignores non-200 replies) and need a reflash from the
installer page. /v1/<league>/frame and everything under /v2 are unaffected.
"""
import json

from flask import Response, request

RETIRED_PREFIX = "/afl"
BODY = json.dumps({"error": "gone", "detail": "this endpoint has been retired; reflash the Doobit at the firmware installer"})


def is_retired(path):
    return path == RETIRED_PREFIX or path.startswith(RETIRED_PREFIX + "/")


def install(bp):
    @bp.before_app_request
    def _retired():
        if is_retired(request.path):
            resp = Response(BODY, 410, mimetype="application/json")
            resp.headers["Cache-Control"] = "no-store"
            return resp
