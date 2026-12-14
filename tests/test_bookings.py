from datetime import datetime, timedelta

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.bookings import router as bookings_router
from app.bookings.models import Booking, BookingItem, Equipment
from app.core.web import TAIPEI
from app.spaces.models import Room


def login(client, account):
    response = client.post(
        "/login",
        data={"email": account, "password": "local-demo-password"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    return client.get("/api/accounts/me").json()["csrf_token"]


def test_bookings_require_login(starter):
    client, _ = starter
    for path in (
        "/bookings",
        "/bookings/1",
        "/bookings/mine",
        "/bookings/admin",
        "/bookings/equipment-availability?booking_date=2026-12-10&start_time=09:10&end_time=10:00",
    ):
        assert client.get(path, follow_redirects=False).status_code == 401
    assert client.post("/bookings/1/apply").status_code == 401
    assert client.post("/bookings/admin/1/approve").status_code == 401


def test_member_booking_quantities_key_and_availability(starter, monkeypatch):
    client, url = starter
    engine = create_engine(url)
    with Session(engine) as db:
        room1 = db.scalar(select(Room).where(Room.code == "DEMO-301"))
        room2 = db.scalar(select(Room).where(Room.code == "DEMO-402"))
        key_eq = db.scalar(select(Equipment).where(Equipment.code == "DEMO-KEY"))
        pointer_eq = db.scalar(select(Equipment).where(Equipment.code == "DEMO-POINTER"))
        laptop_eq = db.scalar(select(Equipment).where(Equipment.code == "DEMO-LAPTOP"))

    csrf = login(client, "member")

    index_resp = client.get("/bookings", follow_redirects=False)
    assert index_resp.status_code == 303
    assert index_resp.headers["location"] == f"/bookings/{room1.id}"

    week_resp = client.get(f"/bookings/{room1.id}")
    assert week_resp.status_code == 200
    assert "DEMO-301" in week_resp.text
    assert 'aria-label="教室鑰匙（預設必借）"' in week_resp.text
    assert f'name="qty_{key_eq.id}" value="1"' in week_resp.text

    assert client.get(f"/bookings/{room1.id}/apply").status_code == 405

    fixed_now = datetime(2026, 12, 4, 12, 0, tzinfo=TAIPEI)

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed_now if tz is None else fixed_now.astimezone(tz)

    monkeypatch.setattr(bookings_router, "datetime", FixedDateTime)

    today_str = fixed_now.date().isoformat()
    future_day = (fixed_now.date() + timedelta(days=3)).isoformat()
    past_day = (fixed_now.date() - timedelta(days=1)).isoformat()

    base_form = {
        "csrf_token": csrf,
        "booking_date": future_day,
        "start_time": "13:30",
        "end_time": "15:20",
        "purpose": "系學會幹部會議",
        f"qty_{pointer_eq.id}": "3",
        f"qty_{laptop_eq.id}": "2",
    }

    assert client.post(f"/bookings/{room1.id}/apply", data={**base_form, "csrf_token": "bad"}).status_code == 403
    assert client.post(f"/bookings/{room1.id}/apply", data={**base_form, "booking_date": past_day}).status_code == 400
    past_today = client.post(
        f"/bookings/{room1.id}/apply",
        data={**base_form, "booking_date": today_str, "start_time": "09:10", "end_time": "11:00"},
    )
    assert past_today.status_code == 400
    assert "不能申請已過去的時段" in past_today.text

    assert client.post(f"/bookings/{room1.id}/apply", data={**base_form, "end_time": "13:00"}).status_code == 400
    assert client.post(f"/bookings/{room1.id}/apply", data={**base_form, "start_time": "07:30"}).status_code == 400
    assert client.post(f"/bookings/{room1.id}/apply", data={**base_form, "purpose": "   "}).status_code == 400
    off_period = client.post(f"/bookings/{room1.id}/apply", data={**base_form, "start_time": "13:10"})
    assert off_period.status_code == 400
    assert "上課節次" in off_period.json()["error"]
    assert client.post(f"/bookings/{room1.id}/apply", data={**base_form, "end_time": "15:00"}).status_code == 400

    ok = client.post(f"/bookings/{room1.id}/apply", data=base_form, follow_redirects=False)
    assert ok.status_code == 303
    assert f"/bookings/{room1.id}?week={future_day}&submitted=1" in ok.headers["location"]

    avail_overlap = client.get(
        f"/bookings/equipment-availability?booking_date={future_day}&start_time=14:30&end_time=16:20"
    ).json()["items"]
    by_code_overlap = {item["code"]: item for item in avail_overlap}
    assert by_code_overlap["DEMO-KEY"]["mandatory"] is True
    assert by_code_overlap["DEMO-POINTER"]["remaining_quantity"] == 22  # 預設總庫存 25 - 借走 3
    assert by_code_overlap["DEMO-LAPTOP"]["remaining_quantity"] == 23

    avail_later = client.get(
        f"/bookings/equipment-availability?booking_date={future_day}&start_time=15:30&end_time=16:20"
    ).json()["items"]
    by_code_later = {item["code"]: item for item in avail_later}
    assert by_code_later["DEMO-POINTER"]["remaining_quantity"] == 25
    assert by_code_later["DEMO-LAPTOP"]["remaining_quantity"] == 25

    overlap = client.post(
        f"/bookings/{room1.id}/apply",
        data={**base_form, "start_time": "14:30", "end_time": "16:20"},
    )
    # 時段已有借用：不直接擋下，先回傳需要確認的訊息（前端會彈窗詢問）
    assert overlap.status_code == 409
    assert overlap.json()["conflict"] is True and "仍要申請嗎" in overlap.json()["error"]

    over_qty = client.post(
        f"/bookings/{room2.id}/apply",
        data={
            "csrf_token": csrf,
            "booking_date": future_day,
            "start_time": "14:30",
            "end_time": "16:20",
            "purpose": "超額借用",
            f"qty_{pointer_eq.id}": "23",
        },
    )
    assert over_qty.status_code == 400
    assert "僅剩 22 個" in over_qty.text

    other_room = client.post(
        f"/bookings/{room2.id}/apply",
        data={
            "csrf_token": csrf,
            "booking_date": future_day,
            "start_time": "14:30",
            "end_time": "16:20",
            "purpose": "專題討論",
            f"qty_{pointer_eq.id}": "22",
            f"qty_{laptop_eq.id}": "0",
        },
        follow_redirects=False,
    )
    assert other_room.status_code == 303

    avail_full = client.get(
        f"/bookings/equipment-availability?booking_date={future_day}&start_time=14:30&end_time=15:20"
    ).json()["items"]
    assert next(i for i in avail_full if i["code"] == "DEMO-POINTER")["remaining_quantity"] == 0

    with Session(engine) as db:
        booking = db.scalar(select(Booking).where(Booking.purpose == "系學會幹部會議"))
        assert booking is not None
        assert booking.status == "pending"
        items = {
            item.equipment_id: item.quantity
            for item in db.scalars(select(BookingItem).where(BookingItem.booking_id == booking.id)).all()
        }
        assert items == {key_eq.id: 1, pointer_eq.id: 3, laptop_eq.id: 2}

    mine_resp = client.get("/bookings/mine")
    assert mine_resp.status_code == 200
    assert "教室鑰匙 × 1" in mine_resp.text
    assert "投影筆 × 3" in mine_resp.text
    assert "筆電 × 2" in mine_resp.text
    engine.dispose()


def test_admin_auto_approve_review_checkout_return_inventory_and_search(starter, monkeypatch):
    client, url = starter
    engine = create_engine(url)
    with Session(engine) as db:
        room1 = db.scalar(select(Room).where(Room.code == "DEMO-301"))
        room2 = db.scalar(select(Room).where(Room.code == "DEMO-402"))
        key_eq = db.scalar(select(Equipment).where(Equipment.code == "DEMO-KEY"))
        pointer_eq = db.scalar(select(Equipment).where(Equipment.code == "DEMO-POINTER"))

    fixed_now = datetime(2026, 12, 4, 8, 30, tzinfo=TAIPEI)

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed_now if tz is None else fixed_now.astimezone(tz)

    monkeypatch.setattr(bookings_router, "datetime", FixedDateTime)

    member_csrf = login(client, "member")
    today_str = fixed_now.date().isoformat()
    future_day = (fixed_now.date() + timedelta(days=4)).isoformat()

    assert client.post(
        f"/bookings/{room1.id}/apply",
        data={
            "csrf_token": member_csrf,
            "booking_date": today_str,
            "start_time": "10:10",
            "end_time": "12:00",
            "purpose": "今日個案研討",
            f"qty_{pointer_eq.id}": "2",
        },
        follow_redirects=False,
    ).status_code == 303

    teacher_csrf = login(client, "teacher")
    assert client.post(
        f"/bookings/{room2.id}/apply",
        data={
            "csrf_token": teacher_csrf,
            "booking_date": future_day,
            "start_time": "09:10",
            "end_time": "11:00",
            "purpose": "教師社群聚會",
        },
        follow_redirects=False,
    ).status_code == 303

    with Session(engine) as db:
        b1 = db.scalar(select(Booking).where(Booking.purpose == "今日個案研討"))
        b2 = db.scalar(select(Booking).where(Booking.purpose == "教師社群聚會"))
        b1_id, b2_id = b1.id, b2.id

    assert client.get("/bookings/admin").status_code == 403
    assert client.post(f"/bookings/admin/{b1_id}/approve", data={"csrf_token": teacher_csrf}).status_code == 403
    assert client.post(
        f"/bookings/admin/equipment/{pointer_eq.id}/quantity",
        data={"csrf_token": teacher_csrf, "total_quantity": "8"},
    ).status_code == 403

    admin_csrf = login(client, "admin")
    admin_page = client.get("/bookings/admin")
    assert admin_page.status_code == 200
    assert "開啟借用日曆" in admin_page.text
    assert "測試使用者" in admin_page.text and "審核中" in admin_page.text
    assert "投影筆 × 2" in admin_page.text

    search_teacher = client.get("/bookings/admin?q=測試教師")
    assert search_teacher.status_code == 200
    assert "教師社群聚會" in search_teacher.text
    assert "今日個案研討" not in search_teacher.text

    assert client.post(
        f"/bookings/admin/equipment/{key_eq.id}/quantity",
        data={"csrf_token": admin_csrf, "total_quantity": "3"},
    ).status_code == 400
    assert client.post(
        f"/bookings/admin/equipment/{pointer_eq.id}/quantity",
        data={"csrf_token": admin_csrf, "total_quantity": "8"},
        follow_redirects=False,
    ).status_code == 303
    with Session(engine) as db:
        assert db.get(Equipment, pointer_eq.id).total_quantity == 8

    reject_empty = client.post(
        f"/bookings/admin/{b2_id}/reject",
        data={"csrf_token": admin_csrf, "review_note": "   "},
    )
    assert reject_empty.status_code == 400
    assert "退件時必須填寫審核說明" in reject_empty.text

    assert client.post(
        f"/bookings/admin/{b1_id}/approve",
        data={"csrf_token": admin_csrf, "review_note": "同意借用，請準時領取鑰匙"},
        follow_redirects=False,
    ).status_code == 303
    assert client.post(
        f"/bookings/admin/{b1_id}/checkout",
        data={"csrf_token": admin_csrf},
        follow_redirects=False,
    ).status_code == 303
    assert client.post(
        f"/bookings/admin/{b1_id}/return",
        data={"csrf_token": admin_csrf, "return_note": "鑰匙與設備已完整歸還"},
        follow_redirects=False,
    ).status_code == 303

    avail_after_return = client.get(
        f"/bookings/equipment-availability?booking_date={today_str}&start_time=10:10&end_time=12:00"
    ).json()["items"]
    assert next(i for i in avail_after_return if i["code"] == "DEMO-POINTER")["remaining_quantity"] == 8

    assert client.post(
        f"/bookings/admin/{b2_id}/reject",
        data={"csrf_token": admin_csrf, "review_note": "當日教室進行設備維護"},
        follow_redirects=False,
    ).status_code == 303

    admin_book = client.post(
        f"/bookings/{room2.id}/apply",
        data={
            "csrf_token": admin_csrf,
            "booking_date": future_day,
            "start_time": "09:10",
            "end_time": "11:00",
            "purpose": "管理員系務會議",
            f"qty_{pointer_eq.id}": "2",
        },
        follow_redirects=False,
    )
    assert admin_book.status_code == 303
    assert "auto_approved=1" in admin_book.headers["location"]

    with Session(engine) as db:
        b_admin = db.scalar(select(Booking).where(Booking.purpose == "管理員系務會議"))
        assert b_admin is not None
        assert b_admin.status == "approved"
        assert b_admin.reviewed_at is not None

    week_redirect = client.get(admin_book.headers["location"])
    assert week_redirect.status_code == 200
    assert "借用登記已直接通過" in week_redirect.text

    engine.dispose()


def test_booking_rejects_bad_csrf_and_dates_without_errors(starter):
    client, _ = starter
    login(client, "member")
    room = client.get("/bookings", follow_redirects=False).headers["location"]
    form = {"csrf_token": "測試", "booking_date": "2030-01-01", "start_time": "09:10",
            "end_time": "10:00", "purpose": "x"}
    assert client.post(f"{room}/apply", data=form).status_code == 403
    response = client.get("/bookings/equipment-availability",
                          params={"booking_date": "0001-01-01", "start_time": "08:00", "end_time": "09:00"})
    assert response.status_code == 422


def test_admin_sees_message_when_approving_booking_for_deactivated_room(starter):
    from datetime import timezone

    from sqlalchemy import update

    from app.accounts.models import User

    client, url = starter
    engine = create_engine(url)
    start = datetime.now(timezone.utc) + timedelta(days=30)
    with Session(engine) as db, db.begin():
        room = db.scalar(select(Room).where(Room.code == "DEMO-402"))
        member = db.scalar(select(User).where(User.email == "member@example.test"))
        booking = Booking(room_id=room.id, requester_id=member.id, starts_at=start,
                          ends_at=start + timedelta(hours=1), purpose="停用前送出的申請")
        db.add(booking)
        db.flush()
        booking_id = booking.id
        db.execute(update(Room).where(Room.id == room.id).values(active=False))

    csrf = login(client, "admin")
    response = client.post(f"/bookings/admin/{booking_id}/approve", data={"csrf_token": csrf})
    assert response.status_code == 409
    assert response.headers["content-type"].startswith("text/html")
    assert "這間教室已停用或不開放借用，無法核准" in response.text
    assert "停用前送出的申請" in response.text

    rejected = client.post(f"/bookings/admin/{booking_id}/reject",
                           data={"csrf_token": csrf, "review_note": "教室已停用"}, follow_redirects=False)
    assert rejected.status_code == 303
    with Session(engine) as db:
        assert db.get(Booking, booking_id).status == "rejected"
    engine.dispose()


def test_admin_list_puts_open_bookings_first_and_can_delete(starter):
    from datetime import timezone

    from app.accounts.models import User

    client, url = starter
    engine = create_engine(url)
    now = datetime.now(timezone.utc)
    with Session(engine) as db, db.begin():
        room = db.scalar(select(Room).where(Room.code == "DEMO-402"))
        member = db.scalar(select(User).where(User.email == "member@example.test"))
        key = db.scalar(select(Equipment).where(Equipment.code == "DEMO-KEY"))

        def add(purpose, status, starts_at, **extra):
            booking = Booking(room_id=room.id, requester_id=member.id, starts_at=starts_at,
                              ends_at=starts_at + timedelta(hours=1), purpose=purpose, status=status, **extra)
            db.add(booking)
            db.flush()
            db.add(BookingItem(booking_id=booking.id, equipment_id=key.id, quantity=1))
            return booking.id

        later = now + timedelta(days=40)
        add("已歸還的紀錄", "returned", later + timedelta(days=5), returned_at=now)
        add("待領用的紀錄", "approved", later + timedelta(days=4))
        add("借用中的紀錄", "checked_out", later + timedelta(days=3), checked_out_at=now)
        add("逾期未還的紀錄", "checked_out", now - timedelta(days=2), checked_out_at=now - timedelta(days=2))
        pending_id = add("待審核的紀錄", "pending", later)

    csrf = login(client, "admin")
    page = client.get("/bookings/admin").text
    order = ["待審核的紀錄", "逾期未還的紀錄", "借用中的紀錄", "待領用的紀錄", "已歸還的紀錄"]
    positions = [page.index(purpose) for purpose in order]
    assert positions == sorted(positions)
    assert "刪除借用紀錄" in page

    deleted = client.post(f"/bookings/admin/{pending_id}/delete", data={"csrf_token": csrf}, follow_redirects=False)
    assert deleted.status_code == 303 and "notice=deleted" in deleted.headers["location"]
    with Session(engine) as db:
        assert db.get(Booking, pending_id) is None
        assert db.scalar(select(BookingItem).where(BookingItem.booking_id == pending_id)) is None
    again = client.post(f"/bookings/admin/{pending_id}/delete", data={"csrf_token": csrf})
    assert again.status_code == 404 and "可能已被刪除" in again.text

    client.post("/logout", data={"csrf_token": csrf})
    member_csrf = login(client, "member")
    assert client.post(f"/bookings/admin/{pending_id}/delete", data={"csrf_token": member_csrf}).status_code == 403
    engine.dispose()


def test_conflicting_request_needs_confirmation_and_admin_resolves_it(starter, monkeypatch):
    client, url = starter
    engine = create_engine(url)
    with Session(engine) as db:
        room = db.scalar(select(Room).where(Room.code == "DEMO-301"))
    fixed_now = datetime(2026, 12, 4, 8, 30, tzinfo=TAIPEI)

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed_now if tz is None else fixed_now.astimezone(tz)

    monkeypatch.setattr(bookings_router, "datetime", FixedDateTime)
    day = (fixed_now.date() + timedelta(days=5)).isoformat()

    # 管理員先借 → 自動通過
    admin_csrf = login(client, "admin")
    form = {"csrf_token": admin_csrf, "booking_date": day, "start_time": "09:10", "end_time": "10:00", "purpose": "管理員先借"}
    assert client.post(f"/bookings/{room.id}/apply", data=form, follow_redirects=False).status_code == 303

    # 一般使用者在同時段申請 → 先要確認；確認後才送出，狀態是審核中
    client.post("/logout", data={"csrf_token": admin_csrf})
    member_csrf = login(client, "member")
    member_form = {**form, "csrf_token": member_csrf, "purpose": "我也要借"}
    asked = client.post(f"/bookings/{room.id}/apply", data=member_form)
    assert asked.status_code == 409 and asked.json()["conflict"] is True and "已通過 1 筆" in asked.json()["error"]
    with Session(engine) as db:
        assert db.scalar(select(Booking).where(Booking.purpose == "我也要借")) is None
    forced = client.post(f"/bookings/{room.id}/apply", data={**member_form, "force": "1"}, follow_redirects=False)
    assert forced.status_code == 303 and "conflict=1" in forced.headers["location"]
    page = client.get(forced.headers["location"])
    assert "已列入管理員的衝突名單" in page.text
    assert client.get("/bookings/admin/conflicts").status_code == 403

    # 管理員在衝突名單看到它；沒有 force 不能通過，按「通過」(force) 才通過
    client.post("/logout", data={"csrf_token": member_csrf})
    admin_csrf = login(client, "admin")
    conflicts = client.get("/bookings/admin/conflicts")
    assert conflicts.status_code == 200 and "我也要借" in conflicts.text and "管理員先借" in conflicts.text
    with Session(engine) as db:
        booking_id = db.scalar(select(Booking.id).where(Booking.purpose == "我也要借"))
    blocked = client.post(f"/bookings/admin/{booking_id}/approve",
                          data={"csrf_token": admin_csrf, "return_to": "conflicts"})
    assert blocked.status_code == 400 and "已有已核准或借用中的紀錄" in blocked.text
    reject_without_note = client.post(f"/bookings/admin/{booking_id}/reject",
                                      data={"csrf_token": admin_csrf, "return_to": "conflicts"})
    assert reject_without_note.status_code == 400 and "必須填寫審核說明" in reject_without_note.text
    rejected = client.post(f"/bookings/admin/{booking_id}/reject", follow_redirects=False,
                           data={"csrf_token": admin_csrf, "return_to": "conflicts", "review_note": "時段已被借用"})
    assert rejected.status_code == 303 and rejected.headers["location"].startswith("/bookings/admin/conflicts")
    assert "目前沒有衝突的借用申請" in client.get("/bookings/admin/conflicts").text
    engine.dispose()
