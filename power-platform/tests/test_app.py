"""Taps through the real app formulas, with the real flow logic behind them.

Needs the .NET 9 SDK: `dotnet build tests/powerfx -c Release` first. Set COFFEE_PREVIEW to a folder to
also write an approximate HTML preview of each step there.
"""
import os
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1])]
import flows  # noqa: E402
from app_runner import App  # noqa: E402
from simulator import Run, SharePoint  # noqa: E402

OWNER = ("Shop Owner", "Owner@school.test")
ANA = ("Ana Lee", "ana@school.test")


@pytest.fixture
def site():
    s = SharePoint(OWNER)
    Run(flows.setup(), s).finish()
    return s


@pytest.fixture
def open_app(site):
    apps = []

    def start(user, **size):
        apps.append(App(site, user, **size))
        return apps[-1]
    yield start
    for a in apps:
        a.close()


def snap(app, name):
    page = app.page()
    if os.environ.get("COFFEE_PREVIEW"):
        (Path(os.environ["COFFEE_PREVIEW"]) / f"{name}.html").write_text(page, encoding="utf-8")


def checkout(app, window="Mid Break"):
    app.tap("NavCart")
    app.tap("WindowButton", Name=window)
    app.tap("PlaceButton")


def test_every_formula_runs_on_every_view(open_app):
    """Drawing evaluates every visible property, so a broken formula fails here."""
    for size in ({"width": 1000, "height": 720}, {"width": 390, "height": 760}):
        app = open_app(OWNER, **size)
        for tab in ("NavMenu", "NavCart", "NavOrders", "NavQueue"):
            app.tap(tab)
            assert app.page() and app.get("varError") in ("", None)


def test_order_from_menu_to_pickup(site, open_app):
    student = open_app(ANA, width=390, height=760)
    student.tap("MenuAdd", Name="Latte")
    student.tap("MenuMore", Name="Latte")
    snap(student, "1-menu")
    student.tap("NavCart")
    student.tap("WindowButton", Name="Mid Break")
    student.type("NotesInput", "Less ice")
    snap(student, "2-cart")
    student.tap("PlaceButton")
    assert student.get("varError") in ("", None)
    assert student.get("varView") == "orders" and student.get("CountRows(colCart)") == 0
    [order] = site.rows("CoffeeOrders")
    assert (order["StudentEmail"], order["Notes"], order["Status"]) == ("ana@school.test", "Less ice", "confirmed")

    staff = open_app(OWNER)
    staff.tap("NavQueue")
    number = order["Title"]
    snap(staff, "3-queue")
    staff.tap("QueueNext", Number=number)
    staff.tap("QueueNext", Number=number)
    student.tap("NavOrders")
    assert student.get("First(colMine).Status") == "ready"
    snap(student, "4-ready")
    student.tap("OrderCollect", Number=number)
    assert site.rows("CoffeeOrders")[0]["Status"] == "collected"
    student.tap("OrderAgain", Number=number)
    assert student.get("colCart") == [{"Cents": student.get('LookUp(colMenu, Name = "Latte").Cents'), "Id": order_item(site, "Latte"), "Name": "Latte", "Qty": 2}]


def order_item(site, title):
    return site.find("CoffeeMenu", Title=title)["Id"]


def test_cancel_needs_a_note_for_other(site, open_app):
    student = open_app(ANA)
    student.tap("MenuAdd", Name="Latte")
    checkout(student)
    staff = open_app(OWNER)
    staff.tap("NavQueue")
    number = site.rows("CoffeeOrders")[0]["Title"]
    staff.tap("QueueCancel", Number=number)
    staff.tap("ReasonButton", Value="other")
    with pytest.raises(AssertionError, match="disabled"):
        staff.tap("CancelConfirm")
    staff.type("CancelNote", 'Machine is "broken"')
    snap(staff, "5-cancel")
    staff.tap("CancelConfirm")
    assert staff.get("varCancelId") == 0
    student.tap("NavOrders")
    assert student.get("First(colMine).Reason") == 'Machine is "broken"'


def test_students_never_see_the_queue(open_app):
    student = open_app(ANA)
    with pytest.raises(AssertionError, match="hidden"):
        student.tap("NavQueue")


def test_rejected_order_keeps_the_cart(site, open_app):
    student = open_app(ANA)
    student.tap("MenuAdd", Name="Latte")
    site.edit("CoffeeMenu", order_item(site, "Latte"), Available=False)
    student.type("NotesInput", "Less ice")
    checkout(student)
    assert student.typed["NotesInput"] == "Less ice"
    assert student.get("varError") and student.get("CountRows(colCart)") == 1 and student.get("varView") == "cart"


def test_sold_out_items_cannot_be_added(site, open_app):
    site.edit("CoffeeMenu", order_item(site, "Latte"), Available=False)
    student = open_app(ANA)
    with pytest.raises(AssertionError, match="disabled"):
        student.tap("MenuAdd", Name="Latte")


def test_history_and_order_filter(open_app):
    student = open_app(ANA)
    student.tap("MenuAdd", Name="Latte")
    checkout(student)
    student.tap("HistoryButton")
    assert student.get("varHistory") is True and student.get("CountRows(colMine)") == 1
    staff = open_app(OWNER)
    staff.tap("NavQueue")
    staff.tap("FilterButton", Value="ready")
    assert staff.value(staff.controls["QueueGallery"], "Items") == []


def test_switching_tab_during_a_load_still_fills_the_menu(open_app, monkeypatch):
    student = open_app(ANA)
    student.run("Clear(colMenu)")
    send = student.send

    def switch_while_waiting(**message):
        return send(**{**message, "formula": message["formula"].replace(".result, \"\")", ".result & If(Set(varMode, \"mine\"); true, \"\"), \"\")")})
    monkeypatch.setattr(student, "send", switch_while_waiting)
    student.tap("NavMenu")
    assert student.get("varMode") == "mine" and student.get("CountRows(colMenu)") == 12


def test_staff_buttons_wait_for_an_update_but_not_for_a_refresh(site, open_app):
    student = open_app(ANA)
    student.tap("MenuAdd", Name="Latte")
    checkout(student)
    staff = open_app(OWNER)
    staff.tap("NavQueue")
    number = site.rows("CoffeeOrders")[0]["Title"]
    staff.run("Set(varBusy, true)")
    staff.tap("QueueNext", Number=number)
    assert site.rows("CoffeeOrders")[0]["Status"] == "preparing" and staff.get("varUpdating") is False
    staff.run("Set(varUpdating, true)")
    with pytest.raises(AssertionError, match="disabled"):
        staff.tap("QueueNext", Number=number)


def test_load_error_clears_once_loading_works_again(open_app, monkeypatch):
    student = open_app(ANA)
    send = student.send
    with monkeypatch.context() as broken:
        broken.setattr(student, "send", lambda **message: send(**{
            **message, "formula": message["formula"].replace('CallFlow("CoffeeGetState", JSON({mode: varMode})).result', '""')}))
        student.tap("NavMenu")
    assert "Could not load" in student.get("varError")
    student.run("Select(RefreshButton)")
    assert student.get("varError") in ("", None)
