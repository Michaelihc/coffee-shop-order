import json
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1])]
import flows  # noqa: E402
from simulator import Run, SharePoint, interleave  # noqa: E402

GET, PLACE, UPDATE, SETUP = flows.get_state(), flows.place_order(), flows.update_order(), flows.setup()
OWNER = ("Shop Owner", "Owner@school.test")
ANA = ("Ana 李", "ana.o'neil@school.test")
BEN = ("Ben", "ben@school.test")


@pytest.fixture
def site():
    s = SharePoint(OWNER)
    run = Run(SETUP, s).finish()
    assert run.errors == []
    return s


def menu_id(site, title):
    return site.find("CoffeeMenu", Title=title)["Id"]


def order_request(site, items, window="Mid Break", payment="pay-at-collect", **extra):
    return {"windowId": site.find("CoffeeWindows", Title=window)["Id"], "payment": payment, "notes": "",
            "items": [{"id": menu_id(site, t), "qty": q} for t, q in items.items()], **extra}


def place(site, user, items, **kw):
    return Run(PLACE, site, user, order_request(site, items, **kw)).finish()


def move(site, user, order_id, status, **extra):
    return Run(UPDATE, site, user, {"id": order_id, "status": status, **extra}).finish()


def state(site, user, mode="full", **extra):
    run = Run(GET, site, user, {"mode": mode, **extra}).finish()
    assert run.errors == []
    return run.answer


def stock(site, title):
    return site.find("CoffeeMenu", Title=title)["Stock"]


def set_amount(site, key, amount):
    site.edit("CoffeeSettings", site.find("CoffeeSettings", Title=key)["Id"], Amount=amount)


def test_setup_creates_everything_once(site):
    assert len(site.rows("CoffeeMenu")) == 12 and len(site.rows("CoffeeWindows")) == 3
    assert site.rows("CoffeeStaff")[0]["Email"] == "owner@school.test"
    again = Run(SETUP, site).finish()
    assert "already has Coffee lists" in again.errors[0]
    assert len(site.rows("CoffeeMenu")) == 12


def test_full_order_journey(site):
    run = place(site, ANA, {"Latte": 1, "Chocolate Muffin": 2}, notes="oat <milk> \"please\"")
    assert run.errors == [] and run.answer == {"ok": True, "order": "L001", "error": ""}
    assert stock(site, "Chocolate Muffin") == 10 and stock(site, "Latte") is None
    order = site.rows("CoffeeOrders")[0]
    assert (order["TotalCents"], order["MadeToOrderQty"], order["ItemsText"]) == (910, 1, "1x Latte, 2x Chocolate Muffin")
    assert order["StudentName"] == "Ana 李" and order["BusinessDate"] == "2026-12-15"

    assert move(site, OWNER, 1, "preparing").answer["ok"]
    ready = move(site, OWNER, 1, "ready")
    assert ready.answer["ok"] and ready.errors == []
    order = site.rows("CoffeeOrders")[0]
    assert order["Slot"] == 1 and len(order["PickupCode"]) == 4
    recipient, text = ready.messages[0]
    assert recipient == ANA[1] and order["PickupCode"] in text and "#L001" in text
    assert move(site, ANA, 1, "collected").answer["ok"]
    assert site.rows("CoffeeOrders")[0]["Status"] == "collected"


def test_prices_come_from_the_list_not_the_app(site):
    request = order_request(site, {"Latte": 1})
    request["items"][0].update(cents=1, price=0.01, name="Free")
    Run(PLACE, site, ANA, request).finish()
    assert site.rows("CoffeeOrders")[0]["TotalCents"] == 350


def test_students_cannot_see_or_change_other_orders(site):
    place(site, ANA, {"Latte": 2})
    seen = state(site, BEN)
    assert seen["isStaff"] is False and seen["queue"] == [] and seen["mine"] == []
    assert seen["load"] == [{"w": 2, "q": 2}] and "ana" not in json.dumps(seen).lower()
    for mode in ("queue", "mine", "history"):
        assert "ana" not in json.dumps(state(site, BEN, mode)).lower()
    for status in ("preparing", "collected", "cancelled"):
        assert move(site, BEN, 1, status, reason="other", note="x").answer == {"ok": False, "error": "Order not found."}
    # Not even their own order, apart from confirming pickup once it is ready.
    assert not move(site, ANA, 1, "preparing").answer["ok"]
    assert not move(site, ANA, 1, "collected").answer["ok"]
    assert site.rows("CoffeeOrders")[0]["Status"] == "confirmed"


def test_staff_see_the_queue(site):
    place(site, ANA, {"Latte": 1})
    seen = state(site, OWNER, "queue")
    assert seen["isStaff"] is True and [o["Title"] for o in seen["queue"]] == ["L001"]
    site.edit("CoffeeOrders", 1, BusinessDate="2026-12-14")
    assert state(site, OWNER, "queue")["queue"] == []


def test_queue_refresh_stays_small(site):
    """The queue screen refreshes all day, and each action counts towards the daily request limit."""
    run = Run(GET, site, OWNER, {"mode": "queue"})
    run.finish()
    assert sum(step["status"] != "Skipped" for step in run.results.values()) <= 7


def test_history_only_returns_own_orders(site):
    place(site, ANA, {"Latte": 1})
    place(site, BEN, {"Cookie": 1})
    site.edit("CoffeeOrders", 1, BusinessDate="2026-11-01")
    assert [o["Title"] for o in state(site, ANA, "history")["mine"]] == ["L001"]
    assert state(site, ANA, "mine")["mine"] == []


@pytest.mark.parametrize("change, message", [
    ({"items": []}, "cart is empty"),
    ({"payment": "free"}, "payment method"),
    ({"items": [{"id": 1, "qty": 0}]}, "at least 1"),
    ({"items": [{"id": 1, "qty": -5}]}, "at least 1"),
    ({"items": [{"id": 8, "qty": 1}, {"id": 8, "qty": 1}]}, "listed twice"),
    ({"items": [{"id": 999, "qty": 1}]}, "not available"),
    ({"items": [{"id": 1, "qty": 11}]}, "limited to 10 items"),
    ({"windowId": 999}, "window is closed"),
    ({"windowId": None}, "window is closed"),
    ({"items": [{"id": 1, "qty": "lots"}]}, "could not be placed"),
    ({"items": "nonsense"}, "could not be placed"),
])
def test_bad_requests_are_refused(site, change, message):
    run = Run(PLACE, site, ANA, {**order_request(site, {"Latte": 1}), **change}).finish()
    assert run.answer["ok"] is False and message in run.answer["error"]
    assert site.rows("CoffeeOrders") == []


def test_unreadable_request_still_gets_an_answer(site):
    run = Run(PLACE, site, ANA, "{not json").finish()
    assert run.answer["ok"] is False and site.rows("CoffeeOrders") == []


def test_unknown_caller_is_refused(site):
    run = Run(PLACE, site, None, order_request(site, {"Latte": 1})).finish()
    assert "could not be identified" in run.answer["error"]


def test_spending_limits(site):
    set_amount(site, "MaxOrderTotal", 10)
    assert "limited to ¥10.00" in place(site, ANA, {"Latte": 3}).answer["error"]
    set_amount(site, "DailySpendLimit", 12)
    assert place(site, ANA, {"Latte": 2}).answer["ok"]
    refused = place(site, ANA, {"Latte": 2}).answer["error"]
    assert "¥12.00" in refused and "Already ordered today: ¥7.00" in refused
    assert place(site, BEN, {"Latte": 2}).answer["ok"]
    # A cancelled order no longer counts.
    move(site, OWNER, 1, "cancelled", reason="out-of-stock")
    assert place(site, ANA, {"Latte": 2}).answer["ok"]


def test_window_cap(site):
    site.edit("CoffeeWindows", 2, Cap=2)
    assert place(site, ANA, {"Latte": 2}).answer["ok"]
    assert "window is full" in place(site, BEN, {"Latte": 1}).answer["error"]
    assert place(site, BEN, {"Cookie": 1}).answer["ok"], "pre-made items do not use the cap"
    set_amount(site, "EnforceWindowCap", 0)
    assert place(site, BEN, {"Latte": 1}).answer["ok"]


def test_out_of_stock_returns_what_was_already_taken(site):
    site.edit("CoffeeMenu", menu_id(site, "Fruit Cup"), Stock=1)
    run = place(site, ANA, {"Cookie": 3, "Fruit Cup": 2})
    assert run.answer["error"] == "Fruit Cup does not have enough stock left."
    assert (stock(site, "Cookie"), stock(site, "Fruit Cup"), site.rows("CoffeeOrders")) == (20, 1, [])


def test_failed_save_returns_stock(site):
    site.fail_next.append((r"CoffeeOrders'\)/items$", "POST"))
    run = place(site, ANA, {"Cookie": 3})
    assert run.answer["ok"] is False and stock(site, "Cookie") == 20


def test_premade_item_without_a_stock_number_is_unlimited(site):
    site.edit("CoffeeMenu", menu_id(site, "Cookie"), Stock=None)
    assert place(site, ANA, {"Cookie": 5}).answer["ok"]
    move(site, OWNER, 1, "cancelled", reason="out-of-stock")
    assert stock(site, "Cookie") is None


def test_cancelling(site):
    place(site, ANA, {"Cookie": 3, "Latte": 1})
    assert "Choose a reason" in move(site, OWNER, 1, "cancelled").answer["error"]
    assert "Add a note" in move(site, OWNER, 1, "cancelled", reason="other", note="  ").answer["error"]
    done = move(site, OWNER, 1, "cancelled", reason="other", note="Machine \"broke\" <b>")
    assert done.answer["ok"] and done.errors == [] and stock(site, "Cookie") == 20
    assert "Machine \"broke\" &lt;b>" in done.messages[0][1]
    again = move(site, OWNER, 1, "cancelled", reason="out-of-stock")
    assert again.answer["error"] == "This order has already been updated." and stock(site, "Cookie") == 20


def test_pickup_slots_are_reused_and_run_out(site):
    for i in range(21):
        place(site, (f"S{i}", f"s{i}@school.test"), {"Water Bottle": 1})
        move(site, OWNER, i + 1, "preparing")
    for i in range(20):
        assert move(site, OWNER, i + 1, "ready").answer["ok"]
    assert move(site, OWNER, 21, "ready").answer["error"] == "All pickup slots are in use."
    move(site, OWNER, 7, "collected")
    assert move(site, OWNER, 21, "ready").answer["ok"]
    assert site.lists["CoffeeOrders"]["items"][21]["Slot"] == 7


@pytest.mark.parametrize("seed", range(300))
def test_race_for_the_last_items(site, seed):
    """Six students want two muffins each, but only five are left."""
    site.edit("CoffeeMenu", menu_id(site, "Chocolate Muffin"), Stock=5)
    runs = [Run(PLACE, site, (f"S{i}", f"s{i}@school.test"), order_request(site, {"Cookie": 1, "Chocolate Muffin": 2}))
            for i in range(6)]
    interleave(runs, seed)
    won = [r for r in runs if r.answer["ok"]]
    assert len(won) == 2 and len(site.rows("CoffeeOrders")) == 2
    assert stock(site, "Chocolate Muffin") == 1 and stock(site, "Cookie") == 18
    assert len({r.answer["order"] for r in won}) == 2


@pytest.mark.parametrize("seed", range(100))
def test_race_to_update_one_order(site, seed):
    """Two staff cancel while another marks it ready. It is cancelled once and stock returns once."""
    place(site, ANA, {"Cookie": 3})
    move(site, OWNER, 1, "preparing")
    runs = [Run(UPDATE, site, OWNER, {"id": 1, "status": s, "reason": "out-of-stock"}) for s in ("cancelled", "cancelled", "ready")]
    interleave(runs, seed)
    cancelled, ready = sum(r.answer["ok"] for r in runs[:2]), runs[2].answer["ok"]
    # Ready and then cancelled is a valid sequence, so both can succeed. Cancelled then ready is not.
    assert cancelled == 1 or (cancelled == 0 and ready)
    assert site.rows("CoffeeOrders")[0]["Status"] == ("cancelled" if cancelled else "ready")
    assert stock(site, "Cookie") == (20 if cancelled else 17)
    assert sum(len(r.messages) for r in runs) == cancelled + ready
