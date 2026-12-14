from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.accounts.models import User
from app.accounts.router import password_hasher
from app.core.web import TAIPEI
from app.scheduling.models import Course
from app.spaces.models import Room


def login(client, account):
    response = client.post("/login", data={"email": account, "password": "local-demo-password"},
                           follow_redirects=False)
    assert response.status_code == 303
    return client.get("/api/accounts/me").json()["csrf_token"]


def test_week_requires_login_and_member_can_only_read(starter):
    client, _ = starter
    assert client.get("/scheduling", follow_redirects=False).headers.get("location") == "/login"
    csrf = login(client, "member")
    week = client.get("/scheduling")
    assert week.status_code == 200
    assert week.context["periods"] == (
        ("x", 370, 420), ("y", 430, 480), ("a", 490, 540), ("b", 550, 600),
        ("c", 610, 660), ("d", 670, 720), ("z", 730, 780), ("e", 810, 860),
        ("f", 870, 920), ("g", 930, 980), ("h", 990, 1040), ("i", 1050, 1100),
        ("j", 1110, 1160), ("k", 1170, 1220), ("l", 1230, 1280), ("m", 1290, 1340),
    )
    assert "06:10 – 07:00" in week.text
    assert "13:30 – 14:20" in week.text
    assert "21:30 – 22:20" in week.text
    assert client.get("/scheduling/courses/new").status_code == 403
    assert client.get("/scheduling/conflicts").status_code == 403
    assert client.post("/scheduling/courses", data={"csrf_token": csrf}).status_code == 403


def test_teacher_crud_and_admin_assignment_conflicts_and_move(starter):
    client, url = starter
    engine = create_engine(url)
    with Session(engine) as db, db.begin():
        other = User(email="other@example.test", display_name="另一位教師", role="teacher",
                     status="approved", password_hash=password_hasher.hash("local-demo-password"))
        db.add(other)
        db.flush()
        other_id = other.id
        teacher_id = db.scalar(select(User.id).where(User.email == "teacher@example.test"))
        room_id = db.scalar(select(Room.id).where(Room.code == "DEMO-301"))
        second_room_id = db.scalar(select(Room.id).where(Room.code == "DEMO-402"))

    day = datetime.now(TAIPEI).date() + timedelta(days=7)
    following_day = day + timedelta(days=1)
    csrf = login(client, "teacher")
    fields = {"title": "測試排課", "room_id": room_id, "starts_at": f"{day}T09:10",
              "ends_at": f"{day}T10:00", "csrf_token": csrf}
    assert client.post("/scheduling/courses", data={**fields, "csrf_token": "wrong"}).status_code == 403
    assert client.post("/scheduling/courses", data={**fields, "ends_at": fields["starts_at"]}).status_code == 422
    for start, end in (("09:00", "10:00"), ("13:30", "14:30"), ("13:30:01", "14:20")):
        invalid = {**fields, "starts_at": f"{day}T{start}", "ends_at": f"{day}T{end}"}
        assert client.post("/scheduling/courses", data=invalid).status_code == 422
    assert client.post("/scheduling/courses", data=fields, follow_redirects=False).status_code == 303
    with Session(engine) as db:
        course = db.scalar(select(Course).where(Course.title == fields["title"]))
        course_id = course.id
        assert course.status == "requested"
        assert course.starts_at.replace(tzinfo=timezone.utc) == datetime.fromisoformat(f"{day}T01:10+00:00")
    base = f"/scheduling/courses/{course_id}"
    assert "測試排課" in client.get("/scheduling/courses").text
    assert client.post(base, data={**fields, "title": "教師已修改"}, follow_redirects=False).status_code == 303
    assert client.post(f"{base}/move").status_code == 403

    csrf = login(client, "other@example.test")
    assert "教師已修改" not in client.get("/scheduling/courses").text
    assert client.get(f"{base}/edit").status_code == 404
    assert client.post(base, data={**fields, "csrf_token": csrf}).status_code == 404
    assert client.post(f"{base}/delete", data={"csrf_token": csrf}).status_code == 404

    csrf = login(client, "admin")
    assigned = {**fields, "csrf_token": csrf, "teacher_id": other_id, "status": "confirmed"}
    assert client.post(base, data=assigned, follow_redirects=False).status_code == 303
    for title, room, owner, start, end in (
        ("教師時段衝突", second_room_id, other_id, "09:10", "10:00"),
        ("教室時段衝突", room_id, teacher_id, "09:10", "10:00"),
        ("連續課程", room_id, other_id, "10:10", "11:00"),
    ):
        data = {**assigned, "title": title, "room_id": room, "teacher_id": owner,
                "starts_at": f"{day}T{start}",
                "ends_at": f"{day}T{end}"}
        assert client.post("/scheduling/courses", data=data, follow_redirects=False).status_code == 303

    week = client.get(f"/scheduling?week={day}")
    assert week.status_code == 200 and "測試排課" in week.text and 'draggable="true"' in week.text
    conflicts = client.get("/scheduling/conflicts").text
    assert "教師時段衝突" in conflicts and "同一教師" in conflicts
    assert "教室時段衝突" in conflicts and "同一教室" in conflicts
    assert "連續課程" not in conflicts
    move = {"starts_at": f"{following_day}T14:30", "original_start": f"{day}T09:10:00",
            "original_end": f"{day}T10:00:00"}
    assert client.post(f"{base}/move", json=move).status_code == 403
    invalid_move = {**move, "starts_at": f"{following_day}T14:15"}
    assert client.post(f"{base}/move", json=invalid_move, headers={"X-CSRF-Token": csrf}).status_code == 422
    moved = client.post(f"{base}/move", json=move, headers={"X-CSRF-Token": csrf})
    assert moved.status_code == 200, moved.text
    assert client.post(f"{base}/move", json=move, headers={"X-CSRF-Token": csrf}).status_code == 409
    with Session(engine) as db:
        course = db.get(Course, course_id)
        assert course.teacher_id == other_id and course.status == "confirmed"
        assert course.starts_at.replace(tzinfo=timezone.utc) == datetime.fromisoformat(f"{following_day}T06:30+00:00")
        assert (course.ends_at - course.starts_at).total_seconds() == 3000
    assert "目前沒有時段衝突" in client.get("/scheduling/conflicts").text
    csrf = login(client, "other@example.test")
    assert client.post(f"{base}/delete", data={"csrf_token": csrf}, follow_redirects=False).status_code == 303
    engine.dispose()


def test_move_across_noon_keeps_period_count(starter):
    client, url = starter
    csrf = login(client, "admin")
    engine = create_engine(url)
    day = (datetime.now(TAIPEI).date() + timedelta(days=7)).isoformat()
    with Session(engine) as db, db.begin():
        course = db.scalar(select(Course))
        course.starts_at = datetime.fromisoformat(f"{day}T12:10+08:00").astimezone(timezone.utc)
        course.ends_at = datetime.fromisoformat(f"{day}T14:20+08:00").astimezone(timezone.utc)
        course_id = course.id
    engine.dispose()
    move = {"starts_at": f"{day}T14:30", "original_start": f"{day}T12:10", "original_end": f"{day}T14:20"}
    path = f"/scheduling/courses/{course_id}/move"
    headers = {"X-CSRF-Token": csrf}
    assert client.post(path, json={**move, "starts_at": f"{day}T21:30"}, headers=headers).status_code == 422
    response = client.post(path, json=move, headers=headers)
    assert response.status_code == 200
    assert response.json()["ends_at"] == f"{day}T16:20:00"
