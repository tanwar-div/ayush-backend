#!/usr/bin/env python3
"""
Smoke tests for the KharchIQ API. Hits the real endpoints and checks the responses.

    pip install requests
    python test_api.py

Optional environment variables (set them to unlock more tests):
    BASE_URL      default: https://kharchiq-backend.vercel.app
    BRAND_TOKEN   the value of KHARCHIQ_BRAND_TOKEN on Vercel -> brand tests
    ADMIN_TOKEN   the value of KHARCHIQ_ADMIN_TOKEN on Vercel -> admin tests + full survey flow
    TEST_ORIGIN   origin used for the CORS check (default: https://example.com)

Windows (cmd):         set BRAND_TOKEN=xxx  &  set ADMIN_TOKEN=yyy  &  python test_api.py
Mac / Linux / PowerShell:  BRAND_TOKEN=xxx ADMIN_TOKEN=yyy python test_api.py   (PowerShell: $env:BRAND_TOKEN="xxx")

Each run creates one throwaway user (apitest+<random>@example.com). There is no delete endpoint,
so these accumulate. Receipts, tickets and the test campaign are cleaned up as part of the run.
"""
import base64
import os
import random
import string
import struct
import sys
import zlib
from datetime import date, timedelta
from uuid import uuid4

import requests

BASE = os.getenv("BASE_URL", "https://kharchiq-backend.vercel.app").rstrip("/")
BRAND = os.getenv("BRAND_TOKEN")
ADMIN = os.getenv("ADMIN_TOKEN")
ORIGIN = os.getenv("TEST_ORIGIN", "https://example.com")
STARTER_SURVEY = "7eac7a41-1fca-4a6e-9187-4c33231730a4"  # seeded by the app on first start
RECEIPT_POINTS = 25
RUN = "".join(random.choices(string.ascii_lowercase + string.digits, k=8))

S = {}  # state shared between sections
counts = {"pass": 0, "fail": 0, "warn": 0, "skip": 0}


# ---------------------------------------------------------------- helpers
class Down:
    """Stands in for a response when the request itself failed (timeout, DNS, ...)."""
    status_code, headers, content = 0, {}, b""

    def __init__(self, error):
        self.text = error

    def json(self):
        raise ValueError(self.text)


def call(method, path, token=None, body=None, api=True):
    url = BASE + ("/api/v1" if api else "") + path
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        r = requests.request(method, url, headers=headers, json=body, timeout=90)
    except requests.RequestException as error:
        r = Down(str(error))
    r.label = f"{method:6} {'/api/v1' if api else ''}{path}"
    return r


def check(r, expect=200, test=None, why="", raw=False):
    """PASS if the status is expected and test(body) is true. raw=True passes the response to test."""
    expect = expect if isinstance(expect, tuple) else (expect,)
    ok = r.status_code in expect
    if ok and test:
        try:
            ok = bool(test(r if raw else r.json()))
        except Exception:
            ok = False
    print(f"{'PASS' if ok else 'FAIL'}  {r.label}  [{r.status_code}]" + (f"  ({why})" if why else ""))
    if ok:
        counts["pass"] += 1
    else:
        counts["fail"] += 1
        print(f"        expected status {expect}, got: {r.text[:300]}")
    return r


def skip(what, need):
    counts["skip"] += 1
    print(f"SKIP  {what}  (set {need} to enable)")


def run(section):
    print(f"\n=== {section.__doc__} ===")
    try:
        section()
    except Exception as error:  # a step failed in a way later steps depend on
        counts["fail"] += 1
        print(f"FAIL  section stopped early: {type(error).__name__}: {error}")


def png():
    """A tiny valid PNG with random pixels, so every run uploads a unique image."""
    w = h = 8
    rows = b"".join(b"\x00" + bytes(random.randrange(256) for _ in range(w * 3)) for _ in range(h))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    return base64.b64encode(data).decode()


def is_image(r):
    return r.headers["content-type"].startswith("image/")


def campaign_body(budget=10, points=5):
    # post_survey_proof + not cash = no payment step, so admin can activate it without Cashfree
    return {"cash": False, "post_survey_proof": True, "title": f"[TEST] API check {RUN}",
            "description": "Automated test campaign - ignore.", "city": S["city"], "language": "",
            "budget": budget, "points": points,
            "questions": [{"prompt": "Pick one", "options": ["A", "B"]}]}


# ---------------------------------------------------------------- sections
def public():
    """Public endpoints"""
    check(call("GET", "/health", api=False), test=lambda b: b["status"] == "ok")
    check(call("GET", "/docs", api=False))
    check(call("GET", "/openapi.json", api=False), test=lambda b: "/api/v1/home" in b["paths"])
    r = requests.options(BASE + "/api/v1/home", timeout=90, headers={
        "Origin": ORIGIN, "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization"})
    allowed = r.headers.get("access-control-allow-origin") in ("*", ORIGIN)
    counts["pass" if allowed else "warn"] += 1
    print(f"{'PASS' if allowed else 'WARN'}  CORS preflight from {ORIGIN}"
          + ("" if allowed else "  (add this origin to KHARCHIQ_ORIGINS, or use *)"))


def auth():
    """Signup, login and tokens"""
    S["city"] = f"TestCity-{RUN}"
    reg = {"email": f"apitest+{RUN}@example.com", "password": f"TestPassw0rd-{RUN}",
           "name": "API Tester", "city": S["city"], "language": "English"}
    r = check(call("POST", "/auth/signup", body=reg), test=lambda b: "access_token" in b)
    S["token"] = r.json()["access_token"]
    check(call("POST", "/auth/signup", body=reg), 409, why="duplicate email")
    check(call("POST", "/auth/signup", body={**reg, "email": f"short+{RUN}@example.com", "password": "short"}),
          422, why="password too short")
    check(call("POST", "/auth/login", body={"email": reg["email"], "password": reg["password"]}),
          test=lambda b: "access_token" in b)
    check(call("POST", "/auth/login", body={"email": reg["email"], "password": "wrong-password"}),
          401, why="wrong password")
    check(call("POST", "/auth/google", body={"id_token": "not-a-real-token"}), (401, 503),
          why="invalid Google token")
    check(call("GET", "/home"), 401, why="no token")
    check(call("GET", "/home", "invalid-token"), 401, why="bad token")


def consumer():
    """Consumer endpoints"""
    t = S["token"]
    check(call("GET", "/me", t), test=lambda b: b["city"] == S["city"])
    check(call("POST", "/me", t, {"name": "API Tester 2", "city": S["city"], "language": "Hindi"}),
          test=lambda b: b["name"] == "API Tester 2")
    check(call("GET", "/home", t), test=lambda b: all(k in b for k in ("tasks", "ledger", "consents", "receipts")))
    check(call("GET", "/tasks", t), test=lambda b: any(x["kind"] == "receipt" for x in b))
    check(call("GET", f"/surveys/{STARTER_SURVEY}", t), test=lambda b: b["id"] == STARTER_SURVEY)
    check(call("GET", f"/surveys/{uuid4()}", t), 404, why="unknown survey")
    check(call("GET", "/wallet", t), test=lambda b: b["points"] == 0)
    check(call("GET", "/rewards/catalog", t), test=lambda b: len(b) == 2)
    check(call("POST", "/redemptions", t, {"item": "shopping-voucher", "request_id": f"t-{RUN}"}),
          409, why="not enough points")
    check(call("POST", "/redemptions", t, {"item": "nope", "request_id": f"t-{RUN}"}), 422, why="unknown reward")

    # consents + insights
    for purpose in ("research", "receipts"):
        check(call("POST", "/consents", t, {"purpose": purpose, "granted": True}),
              test=lambda b, p=purpose: p in b["consents"])
    check(call("GET", "/insights", t), 403, why="analytics consent not given yet")
    check(call("POST", "/consents", t, {"purpose": "analytics", "granted": True}),
          test=lambda b: "analytics" in b["consents"])
    check(call("GET", "/insights", t), test=lambda b: {"budget", "spending", "receipts"} <= set(b))
    check(call("POST", "/insights/transactions", t,
               {"title": "Test chai", "amount": 120.5, "category": "Food & dining"}),
          test=lambda b: len(b["spending"]) == 1)
    check(call("POST", "/insights/budget", t, {"budget": 5000}), test=lambda b: b["budget"] == 5000)
    check(call("GET", "/insights", t), test=lambda b: b["budget"] == 5000 and len(b["spending"]) == 1)
    check(call("DELETE", "/consents/analytics", t), test=lambda b: "analytics" not in b["consents"])
    check(call("DELETE", "/consents/bogus", t), 422, why="unknown purpose")

    # receipts
    receipt = {"merchant": f"Test Mart {RUN}", "amount": random.randint(100, 900), "category": "Groceries",
               "date": (date.today() - timedelta(days=1)).isoformat()}
    check(call("POST", "/receipts", t, {**receipt, "image": "bm90LWFuLWltYWdl"}), 422, why="not a real image")
    r = check(call("POST", "/receipts", t, {**receipt, "image": png()}),
              test=lambda b: b["receipts"][0]["status"] == "Pending")
    S["receipt"] = r.json()["receipts"][0]["id"]
    check(call("GET", f"/receipts/{S['receipt']}", t), test=lambda b: b["status"] == "Pending")
    check(call("GET", f"/receipts/{uuid4()}", t), 404, why="unknown receipt")

    # payments (validation only, Cashfree is never called)
    check(call("POST", "/me/payout-account", t, {"phone": "123", "name": "x", "number": "1", "ifsc": "bad"}),
          422, why="invalid bank details")


def roles():
    """Role separation"""
    t = S["token"]
    check(call("GET", "/brands/campaigns", t), 403, why="consumer token on brand area")
    check(call("GET", "/admin/overview", t), 403, why="consumer token on admin area")
    check(call("GET", "/brands/campaigns"), 401, why="no token")
    check(call("GET", "/admin/overview"), 401, why="no token")


def brand_basic():
    """Brand endpoints"""
    check(call("GET", "/brands/campaigns", BRAND), test=lambda b: isinstance(b, list))
    check(call("POST", "/brands/campaigns", BRAND, campaign_body(budget=5, points=10)), 422,
          why="budget below points per response")
    check(call("GET", f"/brands/campaigns/{uuid4()}/analytics", BRAND), 404, why="unknown campaign")
    check(call("POST", f"/brands/campaigns/{uuid4()}/fund", BRAND, {"phone": "9876543210"}), 404,
          why="unknown campaign, Cashfree not called")


def admin_basic():
    """Admin endpoints"""
    t = S["token"]
    r = check(call("GET", "/admin/overview", ADMIN),
              test=lambda b: {"campaigns", "receipts", "tickets", "users", "points_liability"} <= set(b))
    if r.status_code != 200:  # without a working admin token we could not clean up a ticket or receipt
        print("        admin token rejected, skipping the other admin tests so nothing is left behind")
        return
    check(call("POST", f"/admin/campaigns/{uuid4()}/status", ADMIN, {"status": "Active"}), 404,
          why="unknown campaign")
    check(call("POST", f"/admin/redemptions/{uuid4()}/status", ADMIN, {"status": "Resolved"}), 404,
          why="unknown redemption")
    check(call("POST", f"/admin/earnings/{uuid4()}/payout", ADMIN), 404, why="unknown earning, Cashfree not called")
    check(call("GET", f"/admin/receipts/{uuid4()}/image", ADMIN), 404, why="unknown receipt")

    # moderate the receipt uploaded earlier
    before = call("GET", "/wallet", t).json()["points"]
    check(call("GET", "/admin/overview", ADMIN),
          test=lambda b: any(x["id"] == S["receipt"] for x in b["receipts"]), why="receipt is in the pending queue")
    check(call("GET", f"/admin/receipts/{S['receipt']}/image", ADMIN), raw=True, test=is_image)
    r = check(call("POST", f"/admin/receipts/{S['receipt']}/status", ADMIN, {"status": "Approved"}),
              test=lambda b: b["status"] == "Approved")
    S["approved"] = r.status_code == 200
    check(call("GET", "/wallet", t), test=lambda b: b["points"] == before + RECEIPT_POINTS,
          why=f"+{RECEIPT_POINTS} points for the approved receipt")

    # support ticket round trip
    check(call("POST", "/support", t, {"title": "API test ticket", "detail": "Automated test - ignore."}),
          test=lambda b: len(b["tickets"]) == 1)
    ticket = call("GET", "/home", t).json()["tickets"][0]["id"]
    check(call("GET", "/admin/overview", ADMIN), test=lambda b: any(x["id"] == ticket for x in b["tickets"]),
          why="ticket is in the admin queue")
    check(call("POST", f"/admin/tickets/{ticket}/resolve", ADMIN), test=lambda b: b["status"] == "Resolved")


def survey_flow():
    """Full survey flow: brand creates -> admin approves -> consumer answers -> admin reviews"""
    t, campaign, closed = S["token"], None, False
    if (call("GET", "/admin/overview", ADMIN).status_code != 200
            or call("GET", "/brands/campaigns", BRAND).status_code != 200):
        counts["skip"] += 1  # creating a campaign we cannot approve or close would leave junk behind
        print("SKIP  full survey flow  (the brand or admin token was rejected, nothing was created)")
        return
    try:
        r = check(call("POST", "/brands/campaigns", BRAND, campaign_body()), 201, test=lambda b: b["status"] == "Draft")
        campaign = r.json()["id"]
        check(call("GET", "/brands/campaigns", BRAND), test=lambda b: any(c["id"] == campaign for c in b))
        check(call("POST", f"/brands/campaigns/{campaign}/fund", BRAND, {"phone": "9876543210"}), 404,
              why="free campaign has nothing to fund")
        check(call("POST", f"/brands/campaigns/{campaign}/status", BRAND, {"status": "In review"}),
              test=lambda b: b["status"] == "In review")
        check(call("POST", f"/admin/campaigns/{campaign}/status", ADMIN, {"status": "Active"}),
              test=lambda b: b["status"] == "Active")
        check(call("GET", f"/surveys/{campaign}", t), test=lambda b: b["id"] == campaign)

        before = call("GET", "/wallet", t).json()["points"]
        check(call("POST", f"/surveys/{campaign}/responses", t, {"answers": ["A"]}),
              test=lambda b: campaign in b["completed"] and b["review_proofs"][0]["status"] == "Awaiting image")
        check(call("GET", "/wallet", t), test=lambda b: b["points"] == before + 5, why="+5 points for the survey")

        proof = call("GET", "/home", t).json()["review_proofs"][0]["response_id"]
        check(call("POST", f"/review-proofs/{proof}", t, {"image": png()}),
              test=lambda b: b["review_proofs"][0]["status"] == "Pending")
        check(call("GET", f"/admin/review-proofs/{proof}/image", ADMIN), raw=True, test=is_image)
        check(call("GET", f"/admin/review-proofs/{proof}/questions/0/image", ADMIN), 404,
              why="this campaign has no per-question image")
        check(call("POST", f"/admin/review-proofs/{proof}/status", ADMIN, {"status": "Approved"}),
              test=lambda b: b["status"] == "Approved")
        check(call("GET", f"/brands/campaigns/{campaign}/analytics", BRAND), test=lambda b: b["responses"] == 1)
        check(call("POST", f"/brands/campaigns/{campaign}/status", BRAND, {"status": "Completed"}),
              test=lambda b: b["status"] == "Completed", why="close the test campaign")
        closed = True
    finally:
        if campaign and not closed:  # make sure a half-finished test never leaves a live campaign behind
            if call("POST", f"/brands/campaigns/{campaign}/status", BRAND, {"status": "Completed"}).status_code != 200:
                call("POST", f"/admin/campaigns/{campaign}/status", ADMIN, {"status": "Rejected"})
            print("        cleanup: closed the unfinished test campaign")


def cleanup():
    """Cleanup: revoke the test user's consents"""
    t = S["token"]
    # revoking withdraws a still-pending receipt; an already approved one stays approved
    check(call("DELETE", "/consents/receipts", t),
          test=lambda b: b["receipts"][0]["status"] == ("Approved" if S.get("approved") else "Withdrawn"))
    check(call("DELETE", "/consents/research", t), test=lambda b: "research" not in b["consents"])


# ---------------------------------------------------------------- main
def main():
    print(f"Testing {BASE}   (brand token: {'yes' if BRAND else 'no'}, admin token: {'yes' if ADMIN else 'no'})")
    run(public)
    run(auth)
    if "token" not in S:
        print("\nCould not create a test account, so the remaining tests were skipped.")
    else:
        run(consumer)
        run(roles)
        if BRAND:
            run(brand_basic)
        else:
            skip("brand endpoints", "BRAND_TOKEN")
        if ADMIN:
            run(admin_basic)
        else:
            skip("admin endpoints and support tickets", "ADMIN_TOKEN")
        if BRAND and ADMIN:
            run(survey_flow)
        else:
            skip("full survey flow", "BRAND_TOKEN and ADMIN_TOKEN")
        if "receipt" in S:
            run(cleanup)

    print(f"\n{counts['pass']} passed, {counts['fail']} failed, {counts['warn']} warnings, {counts['skip']} skipped")
    sys.exit(1 if counts["fail"] else 0)


if __name__ == "__main__":
    main()
