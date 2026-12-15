import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, NaiveDatetime
from sqlalchemy import or_, select, update

from app.accounts.models import User
from app.accounts.router import ActiveSession, OptionalUser, require_role
from app.core.db import Db
from app.core.web import TAIPEI, templates
from app.scheduling.calendar import (
    PERIODS, STATUSES, clock, conflicts_query, course_rows, day_start, local_datetime, local_value,
    moved_end, period_count, week_layout,
)
from app.scheduling.models import Course
from app.spaces.models import Room
from app.spaces.occupancy import has_active_booking, lock_room

router = APIRouter(prefix="/scheduling", tags=["scheduling"])
Editor = Annotated[User, Depends(require_role("teacher", "admin"))]
Admin = Annotated[User, Depends(require_role("admin"))]
CsrfToken = Annotated[str, Form()]


class CourseForm(BaseModel):
    title: str = ""
    room_id: str = ""
    starts_at: str = ""
    ends_at: str = ""
    teacher_id: str = ""
    status: str = "requested"
    csrf_token: str = ""
    repeat_weekly: str = ""
    repeat_weeks: str = "16"
    force: str = ""


class CourseMove(BaseModel):
    starts_at: NaiveDatetime
    original_start: NaiveDatetime
    original_end: NaiveDatetime


class BatchMove(CourseMove):
    course_id: int


class BatchMoves(BaseModel):
    moves: list[BatchMove]
    force: bool = False


PERIOD_OPTIONS = tuple((code, clock(start), clock(end)) for code, start, end in PERIODS)
MAX_REPEAT_WEEKS = 52
WEEKDAY_NAMES = "一二三四五六日"


def checked_csrf(login: ActiveSession, token: str) -> None:
    if login is None or not secrets.compare_digest(login.csrf_token.encode(), token.encode()):
        raise HTTPException(403, "登入已失效或表單驗證失敗")


def redirect(path: str) -> RedirectResponse:
    return RedirectResponse(path, status_code=303)


def owned_course(db: Db, user: User, course_id: int) -> Course:
    course = db.get(Course, course_id)
    if course is None or (user.role != "admin" and course.teacher_id != user.id):
        raise HTTPException(404, "找不到課程")
    return course


def selected_id(value: str) -> int | None:
    if value.isascii() and value.isdecimal() and len(value) <= 10:
        number = int(value)
        if 1 <= number <= 2_147_483_647:
            return number
    return None


def form_datetime(value: str) -> datetime:
    value = datetime.fromisoformat(value)
    if value.tzinfo is not None or not 1900 <= value.year <= 9998:
        raise ValueError("時間範圍無效")
    return value.replace(tzinfo=TAIPEI).astimezone(timezone.utc)


@router.get("")
def week_page(request: Request, db: Db, user: OptionalUser, week: date | None = None):
    if user is None:
        return redirect("/login")
    today = datetime.now(TAIPEI).date()
    selected = week or today
    if not 1900 <= selected.year <= 9998:
        raise HTTPException(422, "日期超出可用範圍")
    monday = selected - timedelta(days=selected.weekday())
    next_week = monday + timedelta(days=7)
    rows = db.execute(course_rows.where(
        Course.starts_at < day_start(next_week).astimezone(timezone.utc),
        Course.ends_at > day_start(monday).astimezone(timezone.utc),
    )).all()
    days, first_minute, last_minute = week_layout(monday, rows)
    return templates.TemplateResponse(request, "scheduling/week.html", {
        "days": days, "has_events": bool(rows), "first_minute": first_minute, "last_minute": last_minute,
        "periods": PERIODS, "clock": clock, "period_count": period_count,
        "monday": monday, "sunday": next_week - timedelta(days=1), "today": today,
        "previous": monday - timedelta(days=7), "next_week": next_week,
        "statuses": STATUSES, "local_value": local_value,
    })


@router.get("/courses")
def courses_page(request: Request, db: Db, user: Editor):
    query = course_rows
    if user.role != "admin":
        query = query.where(Course.teacher_id == user.id)
    teachers = []
    if user.role == "admin":
        teachers = db.scalars(select(User).where(
            (User.role == "teacher") & (User.status == "approved")
        ).order_by(User.display_name, User.id)).all()
    return templates.TemplateResponse(request, "scheduling/courses.html", {
        "rows": db.execute(query).all(), "statuses": STATUSES, "local_value": local_value,
        "rooms": db.scalars(select(Room).order_by(Room.code)).all(), "teachers": teachers,
        "period_options": PERIOD_OPTIONS,
    })


@router.get("/conflicts")
def conflicts_page(request: Request, db: Db, user: Admin):
    pairs = db.execute(conflicts_query()).all()
    courses = {course.id: course for pair in pairs for course in pair}
    details = {}
    if courses:
        details = {
            course.id: (teacher, code, room)
            for course, teacher, code, room in db.execute(course_rows.where(Course.id.in_(courses)))
        }
    return templates.TemplateResponse(request, "scheduling/conflicts.html", {
        "pairs": pairs, "details": details, "statuses": STATUSES,
    })


def render_form(request: Request, db: Db, user: User, course: Course | None = None,
                fields: CourseForm | None = None, error: str | None = None,
                error_status: int = 422, conflict_dates: list[str] | None = None):
    rooms = select(Room).where(Room.active.is_(True))
    if course is not None:
        rooms = select(Room).where(or_(Room.active.is_(True), Room.id == course.room_id))
    teachers = []
    if user.role == "admin":
        teacher_condition = (User.role == "teacher") & (User.status == "approved")
        if course is not None:
            teacher_condition = or_(teacher_condition, User.id == course.teacher_id)
        teachers = db.scalars(select(User).where(teacher_condition).order_by(User.display_name, User.id)).all()
    if fields is None:
        if course is not None:
            fields = CourseForm(
                title=course.title, room_id=str(course.room_id), teacher_id=str(course.teacher_id),
                starts_at=local_value(course.starts_at), ends_at=local_value(course.ends_at),
                status=course.status,
            )
        else:
            day = datetime.now(TAIPEI).date().isoformat()
            _, start, end = PERIODS[3]
            fields = CourseForm(starts_at=f"{day}T{clock(start)}", ends_at=f"{day}T{clock(end)}")
    return templates.TemplateResponse(request, "scheduling/form.html", {
        "course": course, "fields": fields, "teachers": teachers, "statuses": STATUSES,
        "rooms": db.scalars(rooms.order_by(Room.code)).all(), "error": error,
        "period_options": PERIOD_OPTIONS, "conflict_dates": conflict_dates or [],
        "max_repeat_weeks": MAX_REPEAT_WEEKS,
    }, status_code=409 if conflict_dates else (error_status if error else 200))


@router.get("/courses/new")
def new_course(request: Request, db: Db, user: Editor):
    return render_form(request, db, user)


@router.get("/courses/{course_id}/edit")
def edit_course(request: Request, db: Db, user: Editor, course_id: int):
    return render_form(request, db, user, owned_course(db, user, course_id))


def save_course(request: Request, db: Db, user: User, fields: CourseForm, course: Course | None = None):
    title = fields.title.strip()
    if not 1 <= len(title) <= 150:
        return render_form(request, db, user, course, fields, "請輸入 1 到 150 字的課程名稱。")
    try:
        start, end = form_datetime(fields.starts_at), form_datetime(fields.ends_at)
    except ValueError:
        return render_form(request, db, user, course, fields, "請輸入有效的開課與下課日期時間。")
    if end <= start:
        return render_form(request, db, user, course, fields, "下課時間必須晚於開課時間。")

    same_times = course is not None and (start, end) == (
        local_datetime(course.starts_at), local_datetime(course.ends_at)
    )
    if not same_times and not period_count(start, end):
        return render_form(request, db, user, course, fields, "請選擇同一天的節次上課與下課時間。")

    room_id = selected_id(fields.room_id)
    room = db.get(Room, room_id) if room_id else None
    if room is None or (not room.active and (course is None or room.id != course.room_id)):
        return render_form(request, db, user, course, fields, "請選擇可使用的教室。")

    teacher_id, status = user.id, "requested"
    if user.role == "admin":
        teacher_id = selected_id(fields.teacher_id)
        teacher = db.get(User, teacher_id) if teacher_id else None
        existing_teacher = teacher is not None and course is not None and teacher.id == course.teacher_id
        if teacher is None or (not existing_teacher and (teacher.role != "teacher" or teacher.status != "approved")):
            return render_form(request, db, user, course, fields, "請選擇已通過審核的教師。")
        if fields.status not in STATUSES:
            return render_form(request, db, user, course, fields, "請選擇有效的排課狀態。")
        teacher_id, status = teacher.id, fields.status
    elif course is not None and (
        course.title, course.room_id, local_datetime(course.starts_at), local_datetime(course.ends_at)
    ) == (title, room.id, start, end):
        return redirect("/scheduling/courses")

    repeats = 1
    if course is None and fields.repeat_weekly == "1":
        weeks = fields.repeat_weeks.strip()
        if not (weeks.isascii() and weeks.isdecimal() and 2 <= int(weeks) <= MAX_REPEAT_WEEKS):
            return render_form(request, db, user, course, fields,
                               f"每週固定借用的週數請填 2 到 {MAX_REPEAT_WEEKS} 之間的整數。")
        repeats = int(weeks)
    occurrences = [
        (start + timedelta(weeks=week), end + timedelta(weeks=week)) for week in range(repeats)
    ]

    room = lock_room(db, room.id)
    if room is None or (not room.active and (course is None or room.id != course.room_id)):
        return render_form(request, db, user, course, fields, "請選擇可使用的教室。")
    # 新增/編輯課程都檢查同教室的課程重疊，待確認課程也要提示後申請者。
    clashes = []
    for first, last in occurrences:
        overlapping_course = select(Course.id).where(
            Course.room_id == room.id,
            Course.starts_at < last,
            Course.ends_at > first,
        )
        if course is not None:
            overlapping_course = overlapping_course.where(Course.id != course.id)
        has_course_conflict = db.scalar(overlapping_course.limit(1)) is not None
        has_booking_conflict = status == "confirmed" and has_active_booking(
            db, room.id, first, last
        )
        if has_course_conflict or has_booking_conflict:
            clashes.append(
                f"{local_datetime(first):%m/%d}（週{WEEKDAY_NAMES[local_datetime(first).weekday()]}）"
                f"{local_datetime(first):%H:%M}～{local_datetime(last):%H:%M}"
            )
    if clashes and fields.force != "1":
        return render_form(request, db, user, course, fields, conflict_dates=clashes)

    if course is not None:
        course.title, course.room_id, course.teacher_id = title, room.id, teacher_id
        course.starts_at, course.ends_at, course.status = start, end, status
    else:
        for first, last in occurrences:
            db.add(Course(title=title, room_id=room.id, teacher_id=teacher_id,
                          starts_at=first, ends_at=last, status=status))
    db.commit()
    return redirect("/scheduling/courses")


@router.post("/courses")
def create_course(request: Request, db: Db, user: Editor, login: ActiveSession,
                  fields: Annotated[CourseForm, Form()]):
    checked_csrf(login, fields.csrf_token)
    return save_course(request, db, user, fields)


@router.post("/courses/move-batch")
def move_courses(db: Db, user: Admin, login: ActiveSession, batch: BatchMoves,
                 x_csrf_token: Annotated[str, Header()] = ""):
    """週曆編輯模式按「儲存」時一次送出所有調整；任何一筆失敗就全部不儲存。"""
    checked_csrf(login, x_csrf_token)
    if not batch.moves:
        raise HTTPException(422, "沒有需要儲存的調整")
    if len({move.course_id for move in batch.moves}) != len(batch.moves):
        raise HTTPException(422, "同一門課程重複調整")
    clashes: list[str] = []
    results = []
    try:
        for move in batch.moves:
            course, next_start, next_end, clash = apply_move(db, user, move.course_id, move, batch.force)
            if clash and not batch.force:
                clashes.append(course.title)
            results.append({"id": course.id, "starts_at": local_value(next_start), "ends_at": local_value(next_end)})
        if clashes:
            db.rollback()
            return JSONResponse({"conflict": True, "courses": clashes,
                                 "detail": "以下課程的新時段已有借用紀錄：" + "、".join(clashes)}, status_code=409)
        db.commit()
    except HTTPException as error:
        db.rollback()
        raise error
    return {"moved": results}


@router.post("/courses/{course_id}")
def update_course(request: Request, db: Db, user: Editor, login: ActiveSession, course_id: int,
                  fields: Annotated[CourseForm, Form()]):
    checked_csrf(login, fields.csrf_token)
    return save_course(request, db, user, fields, owned_course(db, user, course_id))


@router.post("/courses/{course_id}/status")
def update_conflict_course_status(
    db: Db,
    user: Admin,
    login: ActiveSession,
    course_id: int,
    status: Annotated[str, Form()],
    csrf_token: CsrfToken,
):
    checked_csrf(login, csrf_token)
    if status not in STATUSES:
        raise HTTPException(422, "請選擇有效的排課狀態。")
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(404, "找不到課程")
    course.status = status
    db.commit()
    return redirect("/scheduling/conflicts")


@router.post("/courses/{course_id}/delete")
def delete_course(
    db: Db, user: Editor, login: ActiveSession, course_id: int,
    csrf_token: CsrfToken = "", return_to: Annotated[str, Form()] = "",
):
    checked_csrf(login, csrf_token)
    db.delete(owned_course(db, user, course_id))
    db.commit()
    return redirect("/scheduling/conflicts" if user.role == "admin" and return_to == "conflicts"
                    else "/scheduling/courses")


def apply_move(db: Db, user: User, course_id: int, change: CourseMove, force: bool) -> tuple[Course, datetime, datetime, bool]:
    """檢查並套用一筆課程移動（尚未 commit）。最後一個回傳值表示新時段與既有借用衝突。"""
    course = owned_course(db, user, course_id)
    # Compare the times in the same statement as the update so two simultaneous
    # moves cannot silently overwrite one another.
    if (change.original_start.isoformat(), change.original_end.isoformat()) != (
        local_value(course.starts_at), local_value(course.ends_at)
    ):
        raise HTTPException(409, "課程時間已變更，請重新整理週曆")
    try:
        next_start = form_datetime(change.starts_at.isoformat())
    except ValueError:
        raise HTTPException(422, "移動後的時間超出可用範圍") from None
    count = period_count(course.starts_at, course.ends_at)
    next_end = moved_end(next_start, count)
    if next_end is None:
        raise HTTPException(422, "請選擇能容納所有節次的上課時間；舊時段可在編輯課程中調整。")
    next_end = next_end.astimezone(timezone.utc)
    clash = False
    if course.status == "confirmed":
        lock_room(db, course.room_id)
        clash = has_active_booking(db, course.room_id, next_start, next_end)
        if clash and not force:
            return course, next_start, next_end, True
    updated = db.execute(
        update(Course)
        .where(
            Course.id == course.id, Course.room_id == course.room_id, Course.status == course.status,
            Course.starts_at == course.starts_at, Course.ends_at == course.ends_at,
        )
        .values(starts_at=next_start, ends_at=next_end)
        .returning(Course.id)
        .execution_options(synchronize_session=False)
    ).scalar_one_or_none()
    if updated is None:
        raise HTTPException(409, "課程時間已變更，請重新整理週曆")
    return course, next_start, next_end, clash


@router.post("/courses/{course_id}/move")
def move_course(db: Db, user: Admin, login: ActiveSession, course_id: int, change: CourseMove,
                x_csrf_token: Annotated[str, Header()] = ""):
    checked_csrf(login, x_csrf_token)
    course, next_start, next_end, clash = apply_move(db, user, course_id, change, False)
    if clash:
        db.rollback()
        raise HTTPException(409, "此時段已有借用申請或借用紀錄。")
    db.commit()
    return {"starts_at": local_value(next_start), "ends_at": local_value(next_end)}
