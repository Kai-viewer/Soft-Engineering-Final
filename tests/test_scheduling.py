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


def _booking_on(engine, room_id, day, start, end, status="approved"):
    from app.accounts.models import User
    from app.bookings.models import Booking

    with Session(engine) as db, db.begin():
        member = db.scalar(select(User).where(User.email == "member@example.test"))
        db.add(Booking(
            room_id=room_id, requester_id=member.id, status=status, purpose="既有借用",
            starts_at=datetime.fromisoformat(f"{day}T{start}+08:00").astimezone(timezone.utc),
            ends_at=datetime.fromisoformat(f"{day}T{end}+08:00").astimezone(timezone.utc),
        ))


def test_weekly_repeat_creates_courses_and_asks_before_booking_conflicts(starter):
    client, url = starter
    engine = create_engine(url)
    with Session(engine) as db:
        room_id = db.scalar(select(Room.id).where(Room.code == "DEMO-301"))
        teacher_id = db.scalar(select(User.id).where(User.email == "teacher@example.test"))
    day = datetime.now(TAIPEI).date() + timedelta(days=14)
    csrf = login(client, "admin")
    fields = {"title": "每週固定課", "room_id": room_id, "starts_at": f"{day}T09:10",
              "ends_at": f"{day}T10:00", "status": "confirmed", "csrf_token": csrf,
              "repeat_weekly": "1", "repeat_weeks": "4", "teacher_id": teacher_id}
    assert client.post("/scheduling/courses", data={**fields, "repeat_weeks": "1"}).status_code == 422
    assert client.post("/scheduling/courses", data={**fields, "repeat_weeks": "99"}).status_code == 422

    # 第三週已經有人借用：先彈窗詢問，沒有確認就不建立任何課程
    _booking_on(engine, room_id, day + timedelta(weeks=2), "09:10", "10:00")
    asked = client.post("/scheduling/courses", data=fields)
    assert asked.status_code == 409
    assert "這個時段已經有借用了" in asked.text and "data-conflict-force" in asked.text
    with Session(engine) as db:
        assert db.scalars(select(Course).where(Course.title == "每週固定課")).all() == []

    # 按「仍然借用」：四週都建立，既有借用保留，等管理員到衝突名單處理
    forced = client.post("/scheduling/courses", data={**fields, "force": "1"}, follow_redirects=False)
    assert forced.status_code == 303
    with Session(engine) as db:
        courses = db.scalars(select(Course).where(Course.title == "每週固定課").order_by(Course.starts_at)).all()
        assert len(courses) == 4
        assert [(c.starts_at - courses[0].starts_at).days for c in courses] == [0, 7, 14, 21]
        assert {c.room_id for c in courses} == {room_id}
    engine.dispose()


def test_batch_move_is_all_or_nothing_and_confirms_booking_conflicts(starter):
    client, url = starter
    engine = create_engine(url)
    with Session(engine) as db, db.begin():
        teacher_id = db.scalar(select(User.id).where(User.email == "teacher@example.test"))
        room_id = db.scalar(select(Room.id).where(Room.code == "DEMO-301"))
        day = datetime.now(TAIPEI).date() + timedelta(days=21)
        ids = []
        for title, start, end in (("甲課", "09:10", "10:00"), ("乙課", "10:10", "11:00")):
            course = Course(title=title, teacher_id=teacher_id, room_id=room_id, status="confirmed",
                            starts_at=datetime.fromisoformat(f"{day}T{start}+08:00").astimezone(timezone.utc),
                            ends_at=datetime.fromisoformat(f"{day}T{end}+08:00").astimezone(timezone.utc))
            db.add(course)
            db.flush()
            ids.append(course.id)
    csrf = login(client, "admin")
    headers = {"X-CSRF-Token": csrf}
    other_day = day + timedelta(days=1)

    def move(course_id, new_start, old_start, old_end):
        return {"course_id": course_id, "starts_at": f"{other_day}T{new_start}",
                "original_start": f"{day}T{old_start}", "original_end": f"{day}T{old_end}"}

    good_a = move(ids[0], "13:30", "09:10", "10:00")
    good_b = move(ids[1], "14:30", "10:10", "11:00")
    assert client.post("/scheduling/courses/move-batch", json={"moves": [good_a]}).status_code == 403
    assert client.post("/scheduling/courses/move-batch", json={"moves": []}, headers=headers).status_code == 422

    # 其中一筆資料過期 → 全部都不儲存
    stale = {**good_b, "original_start": f"{day}T11:10"}
    failed = client.post("/scheduling/courses/move-batch", json={"moves": [good_a, stale]}, headers=headers)
    assert failed.status_code == 409
    with Session(engine) as db:
        assert db.get(Course, ids[0]).starts_at.replace(tzinfo=timezone.utc) == \
            datetime.fromisoformat(f"{day}T01:10+00:00")

    # 新時段已有借用 → 要確認，確認前不儲存
    _booking_on(engine, room_id, other_day, "13:30", "14:20")
    asked = client.post("/scheduling/courses/move-batch", json={"moves": [good_a, good_b]}, headers=headers)
    assert asked.status_code == 409 and asked.json()["conflict"] is True and "甲課" in asked.json()["detail"]
    with Session(engine) as db:
        assert db.get(Course, ids[0]).starts_at.replace(tzinfo=timezone.utc) == \
            datetime.fromisoformat(f"{day}T01:10+00:00")

    saved = client.post("/scheduling/courses/move-batch", json={"moves": [good_a, good_b], "force": True},
                        headers=headers)
    assert saved.status_code == 200 and len(saved.json()["moved"]) == 2
    with Session(engine) as db:
        assert db.get(Course, ids[0]).starts_at.replace(tzinfo=timezone.utc) == \
            datetime.fromisoformat(f"{other_day}T05:30+00:00")
        assert db.get(Course, ids[1]).starts_at.replace(tzinfo=timezone.utc) == \
            datetime.fromisoformat(f"{other_day}T06:30+00:00")
    engine.dispose()


def test_course_list_has_inline_edit_rows_and_week_has_edit_bar(starter):
    client, _ = starter
    login(client, "admin")
    page = client.get("/scheduling/courses").text
    assert "data-edit-toggle" in page and 'class="schedule-inline"' in page
    assert "data-picker-from" in page and "儲存修改" in page
    week = client.get("/scheduling").text
    assert "data-edit-bar" in week and "data-edit-start" in week
    login(client, "teacher")
    assert "data-edit-bar" not in client.get("/scheduling").text
