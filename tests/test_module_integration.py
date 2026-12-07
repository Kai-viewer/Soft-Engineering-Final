from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.bookings.models import Booking
from app.core.db import make_engine
from app.core.web import TAIPEI
from app.scheduling.models import Course
from app.spaces.models import Room


def login(client, role, **fields):
    response = client.post("/login", data={
        "email": role, "password": "local-demo-password", **fields,
    }, follow_redirects=False)
    assert response.status_code == 303
    return response, client.get("/api/accounts/me").json()


def test_room_details_lead_to_the_same_room_after_login(starter):
    client, _ = starter
    room = next(room for room in client.get("/api/rooms").json() if room["code"] == "DEMO-402")
    room_id = room["id"]
    detail = client.get(f"/rooms/{room_id}")
    assert f'href="/login?booking_room={room_id}"' in detail.text
    form = client.get(f"/login?booking_room={room_id}")
    assert f'name="booking_room" value="{room_id}"' in form.text
    retry = client.post("/login", data={
        "email": "member", "password": "wrong", "booking_room": room_id,
    })
    assert retry.status_code == 401
    assert f'name="booking_room" value="{room_id}"' in retry.text
    response, _ = login(client, "member", booking_room=room_id)
    assert response.headers["location"] == f"/bookings/{room_id}"
    assert f'href="/bookings/{room_id}"' in client.get(f"/rooms/{room_id}").text
    assert f'href="/rooms/{room_id}"' in client.get(f"/bookings/{room_id}").text


def test_room_marked_unbookable_cannot_receive_new_requests(starter):
    client, _ = starter
    engine = make_engine()
    with engine.begin() as connection:
        room_id = connection.execute(update(Room).where(Room.code == "DEMO-402")
                                     .values(bookable=False).returning(Room.id)).scalar_one()
    assert f'/login?booking_room={room_id}' not in client.get(f"/rooms/{room_id}").text
    _, member = login(client, "member")
    assert client.get(f"/bookings/{room_id}").status_code == 404
    response = client.post(f"/bookings/{room_id}/apply", data={
        "csrf_token": member["csrf_token"], "booking_date": datetime.now(TAIPEI).date(),
        "start_time": "09:00", "end_time": "10:00", "purpose": "不可借用測試",
    })
    assert response.status_code == 404
    engine.dispose()


def test_confirmed_courses_and_bookings_cannot_claim_the_same_time(starter):
    client, _ = starter
    engine = make_engine()
    with Session(engine) as db:
        room_id = db.scalar(select(Room.id).where(Room.code == "DEMO-402"))
    day = (datetime.now(TAIPEI).date() + timedelta(days=7)).isoformat()
    _, teacher = login(client, "teacher")
    _, admin = login(client, "admin")
    course = {
        "title": "三模組整合驗收", "teacher_id": teacher["id"], "room_id": room_id,
        "starts_at": f"{day}T09:00", "ends_at": f"{day}T10:00", "status": "confirmed",
        "csrf_token": admin["csrf_token"],
    }
    response = client.post("/scheduling/courses", data=course, follow_redirects=False)
    assert response.status_code == 303
    _, member = login(client, "member")
    week = client.get(f"/bookings/{room_id}?week={day}")
    assert "排課占用" in week.text
    assert 'class="booking-block course-occupied"' in week.text
    form = {"csrf_token": member["csrf_token"], "booking_date": day, "purpose": "借用流程驗收"}
    apply = f"/bookings/{room_id}/apply"
    response = client.post(apply, data={**form, "start_time": "09:30", "end_time": "10:30"})
    assert response.status_code == 400
    assert "已確認排課" in response.json()["error"]
    # Adjacent reservations are allowed.
    response = client.post(apply, data={**form, "start_time": "10:00", "end_time": "11:00"},
                           follow_redirects=False)
    assert response.status_code == 303
    _, admin = login(client, "admin")
    course["csrf_token"] = admin["csrf_token"]
    blocked = client.post("/scheduling/courses", data={
        **course, "starts_at": f"{day}T10:15", "ends_at": f"{day}T11:15",
    })
    assert blocked.status_code == 409
    assert "借用" in blocked.text
    pending = {
        **course, "title": "教室時段志願", "status": "requested",
        "starts_at": f"{day}T10:15", "ends_at": f"{day}T11:15",
    }
    assert client.post("/scheduling/courses", data=pending, follow_redirects=False).status_code == 303
    with Session(engine) as db:
        course_id = db.scalar(select(Course.id).where(Course.title == course["title"]))
        pending_id = db.scalar(select(Course.id).where(Course.title == pending["title"]))
        booking_id = db.scalar(select(Booking.id).where(Booking.purpose == form["purpose"]))
    response = client.post(f"/scheduling/courses/{pending_id}", data={**pending, "status": "confirmed"})
    assert response.status_code == 409
    response = client.post(f"/scheduling/courses/{course_id}/move", json={
        "starts_at": f"{day}T10:00", "original_start": f"{day}T09:00",
        "original_end": f"{day}T10:00",
    }, headers={"X-CSRF-Token": admin["csrf_token"]})
    assert response.status_code == 409
    # Pre-existing overlaps can exist in databases created before integration.
    with Session(engine) as db, db.begin():
        booking = db.get(Booking, booking_id)
        booking.starts_at = datetime.fromisoformat(f"{day}T09:15+08:00").astimezone(timezone.utc)
    response = client.post(f"/bookings/admin/{booking_id}/approve", data={
        "csrf_token": admin["csrf_token"],
    })
    assert response.status_code == 409
    with Session(engine) as db:
        assert db.get(Booking, booking_id).status == "pending"
        assert db.get(Course, pending_id).status == "requested"
    engine.dispose()
