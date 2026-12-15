import secrets
from datetime import date, datetime, time, timedelta, timezone
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import aliased

from app.accounts.models import User
from app.accounts.router import CurrentUser, require_role
from app.bookings.models import ACTIVE_BOOKING_STATUSES, Booking, BookingItem, Equipment
from app.core.db import Db
from app.core.web import TAIPEI, templates
from app.scheduling.calendar import PERIODS, clock
from app.spaces.models import Room
from app.spaces.occupancy import confirmed_courses, lock_room

router = APIRouter(tags=["bookings"])
Admin = Annotated[User, Depends(require_role("admin"))]

KEY_EQUIPMENT_CODE = "DEMO-KEY"
CALENDAR_BOOKING_STATUSES = ("pending", "approved", "checked_out", "returned")
ADMIN_STATUS_FILTERS = ("all", "pending", "approved", "checked_out", "overdue", "returned", "rejected")
ADMIN_NOTICES = {
    "approved": "已核准該筆借用申請。",
    "rejected": "已退件該筆借用申請。",
    "checked_out": "已註記領用借出。",
    "returned": "已確認註記歸還。",
    "equipment_updated": "已更新設備總庫存數量。",
    "deleted": "已刪除該筆借用紀錄。",
    "approved_conflict": "已通過該筆申請（此時段另有借用紀錄，請留意）。",
}

# 管理頁排序：待審核 → 尚未歸還 → 借用中 → 待領用 → 其他紀錄
# 借用時間與暨大上課節次一致（a~d 上午、z 中午、e~h 下午），只能以節次為單位借用
BOOKABLE_PERIODS = tuple(period for period in PERIODS if period[0] in "abcdzefgh")
PERIOD_STARTS = {clock(start) for _, start, _ in BOOKABLE_PERIODS}
PERIOD_ENDS = {clock(end) for _, _, end in BOOKABLE_PERIODS}
OPENING_HOUR, CLOSING_HOUR = 8, 18

ADMIN_PRIORITY = {"pending": 0, "overdue": 1, "checked-out": 2, "approved": 3}


def is_mandatory_key(equipment: Equipment) -> bool:
    return equipment.code == KEY_EQUIPMENT_CODE


def to_taipei(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(TAIPEI)


def verify_csrf(request: Request, csrf_token: str) -> None:
    session_token = getattr(request.state, "csrf_token", None)
    if not session_token or not secrets.compare_digest(csrf_token.encode(), session_token.encode()):
        raise HTTPException(status_code=403, detail="表單驗證失敗，請重新操作")


def get_booking_status(booking: Booking, now: datetime | None = None) -> tuple[str, str]:
    current = now or datetime.now(TAIPEI)
    if booking.status == "pending":
        return "審核中", "pending"
    if booking.status == "approved":
        return "已登記", "approved"
    if booking.status == "checked_out":
        if to_taipei(booking.ends_at) < current:
            return "尚未歸還", "overdue"
        return "借用中", "checked-out"
    if booking.status == "returned":
        return "已歸還", "returned"
    if booking.status == "rejected":
        return "不通過", "rejected"
    if booking.status == "expired":
        return "已逾期", "expired"
    return "未知狀態", "returned"


def expire_uncollected_bookings(db: Db) -> None:
    db.execute(
        update(Booking)
        .where(
            Booking.status == "approved",
            Booking.ends_at <= datetime.now(timezone.utc),
        )
        .values(status="expired")
    )
    db.commit()


def load_equipment_by_booking(db: Db, booking_ids: list[int]) -> dict[int, list[str]]:
    equipment_by_booking: dict[int, list[str]] = {bid: [] for bid in booking_ids}
    if not booking_ids:
        return equipment_by_booking
    rows = db.execute(
        select(BookingItem.booking_id, Equipment.name, BookingItem.quantity)
        .join(Equipment, BookingItem.equipment_id == Equipment.id)
        .where(BookingItem.booking_id.in_(booking_ids))
        .order_by(Equipment.id)
    ).all()
    for booking_id, equipment_name, quantity in rows:
        equipment_by_booking[booking_id].append(f"{equipment_name} × {quantity}")
    return equipment_by_booking


def get_equipment_availability(db: Db, starts_at: datetime, ends_at: datetime) -> list[dict]:
    equipment_list = db.scalars(select(Equipment).order_by(Equipment.id)).all()
    reserved_rows = db.execute(
        select(
            BookingItem.equipment_id,
            func.coalesce(func.sum(BookingItem.quantity), 0),
        )
        .join(Booking, BookingItem.booking_id == Booking.id)
        .where(
            Booking.status.in_(ACTIVE_BOOKING_STATUSES),
            Booking.starts_at < ends_at,
            Booking.ends_at > starts_at,
        )
        .group_by(BookingItem.equipment_id)
    ).all()
    reserved_map = {eq_id: int(qty) for eq_id, qty in reserved_rows}

    items = []
    for eq in equipment_list:
        if is_mandatory_key(eq):
            items.append({
                "id": eq.id,
                "code": eq.code,
                "name": eq.name,
                "mandatory": True,
                "total_quantity": 1,
                "reserved_quantity": 0,
                "remaining_quantity": 1,
            })
        else:
            reserved = reserved_map.get(eq.id, 0)
            remaining = max(0, eq.total_quantity - reserved)
            items.append({
                "id": eq.id,
                "code": eq.code,
                "name": eq.name,
                "mandatory": False,
                "total_quantity": eq.total_quantity,
                "reserved_quantity": reserved,
                "remaining_quantity": remaining,
            })
    return items


def equipment_overview(db: Db, starts_at: datetime, ends_at: datetime) -> list[dict]:
    """顯示所選期間內尖峰同時預約量與可用量；不重複計算不同時段的借用。"""
    def as_utc(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    starts_at = as_utc(starts_at)
    ends_at = as_utc(ends_at)
    equipment_list = db.scalars(
        select(Equipment).where(Equipment.code != KEY_EQUIPMENT_CODE).order_by(Equipment.id)
    ).all()
    reserved_rows = db.execute(
        select(BookingItem.equipment_id, Booking.starts_at, Booking.ends_at, BookingItem.quantity)
        .join(Booking, BookingItem.booking_id == Booking.id)
        .where(
            Booking.status.in_(ACTIVE_BOOKING_STATUSES),
            Booking.starts_at < ends_at,
            Booking.ends_at > starts_at,
            BookingItem.equipment_id.in_([equipment.id for equipment in equipment_list]),
        )
    ).all()

    events_by_equipment: dict[int, list[tuple[datetime, int]]] = {}
    for equipment_id, booking_start, booking_end, quantity in reserved_rows:
        booking_start = as_utc(booking_start)
        booking_end = as_utc(booking_end)
        events = events_by_equipment.setdefault(equipment_id, [])
        events.append((max(booking_start, starts_at), int(quantity)))
        events.append((min(booking_end, ends_at), -int(quantity)))

    peak_by_equipment: dict[int, int] = {}
    for equipment_id, events in events_by_equipment.items():
        # 同一時間先處理歸還（負數），讓首尾相接的借用不被視為重疊。
        current = peak = 0
        for _at, delta in sorted(events, key=lambda event: (event[0], event[1])):
            current += delta
            peak = max(peak, current)
        peak_by_equipment[equipment_id] = peak

    return [
        {
            "id": equipment.id,
            "code": equipment.code,
            "name": equipment.name,
            "total_quantity": equipment.total_quantity,
            "reserved_quantity": peak_by_equipment.get(equipment.id, 0),
            "remaining_quantity": max(
                0, equipment.total_quantity - peak_by_equipment.get(equipment.id, 0)
            ),
        }
        for equipment in equipment_list
    ]


def overlapping_bookings(db: Db, room_id: int, starts_at: datetime, ends_at: datetime,
                         exclude_id: int | None = None) -> list[Booking]:
    query = select(Booking).where(
        Booking.room_id == room_id,
        Booking.status.in_(ACTIVE_BOOKING_STATUSES),
        Booking.starts_at < ends_at,
        Booking.ends_at > starts_at,
    )
    if exclude_id is not None:
        query = query.where(Booking.id != exclude_id)
    return list(db.scalars(query.order_by(Booking.starts_at, Booking.id)))


def conflict_summary(conflicts: list[Booking]) -> str:
    approved = sum(1 for b in conflicts if b.status in ("approved", "checked_out"))
    pending = len(conflicts) - approved
    parts = []
    if approved:
        parts.append(f"已通過 {approved} 筆")
    if pending:
        parts.append(f"審核中 {pending} 筆")
    return "、".join(parts)


def render_admin_conflicts(request: Request, user: User, db: Db, *, notice: str | None = None,
                           error: str | None = None, status_code: int = 200):
    expire_uncollected_bookings(db)
    pending = db.execute(
        select(Booking, Room, User)
        .join(Room, Booking.room_id == Room.id)
        .join(User, Booking.requester_id == User.id)
        .where(Booking.status == "pending")
        .order_by(Booking.starts_at, Booking.id)
    ).all()
    now = datetime.now(TAIPEI)
    pending_ids = [booking.id for booking, _, _ in pending]
    equipment_by_booking = load_equipment_by_booking(db, pending_ids)
    entries = []
    for booking, room, applicant in pending:
        others = overlapping_bookings(db, booking.room_id, booking.starts_at, booking.ends_at, booking.id)
        courses = list(db.scalars(confirmed_courses(booking.room_id, booking.starts_at, booking.ends_at)))
        if not others and not courses:
            continue
        entries.append({
            "booking": booking, "room": room, "applicant": applicant,
            "starts_at": to_taipei(booking.starts_at), "ends_at": to_taipei(booking.ends_at),
            "equipment_names": equipment_by_booking.get(booking.id, []),
            "blocked_by_course": bool(courses),
            "has_approved": any(other.status in ("approved", "checked_out") for other in others),
            "courses": [{"title": course.title, "starts_at": to_taipei(course.starts_at),
                         "ends_at": to_taipei(course.ends_at)} for course in courses],
            "others": [{
                "id": other.id, "status": get_booking_status(other, now)[0],
                "status_slug": get_booking_status(other, now)[1],
                "starts_at": to_taipei(other.starts_at), "ends_at": to_taipei(other.ends_at),
                "purpose": other.purpose, "applicant": db.get(User, other.requester_id),
            } for other in others],
        })
    return templates.TemplateResponse(request, "bookings/admin_conflicts.html", {
        "user": user, "entries": entries, "pending_count": pending_booking_count(db, user),
        "notice_message": ADMIN_NOTICES.get(notice or "", ""), "error_message": error or "",
    }, status_code=status_code)


def pending_booking_count(db: Db, user: User) -> int:
    if user.role != "admin":
        return 0
    return db.scalar(select(func.count(Booking.id)).where(Booking.status == "pending")) or 0


def parse_week_bounds(week: date | None) -> tuple[date, date, date, datetime, datetime]:
    today = datetime.now(TAIPEI).date()
    selected = week or today
    if not 1900 <= selected.year <= 9998:
        raise HTTPException(status_code=422, detail="日期超出可用範圍")
    week_start = selected - timedelta(days=selected.weekday())
    week_end = week_start + timedelta(days=7)
    start_utc = datetime.combine(week_start, time.min, tzinfo=TAIPEI).astimezone(timezone.utc)
    end_utc = datetime.combine(week_end, time.min, tzinfo=TAIPEI).astimezone(timezone.utc)
    return today, week_start, week_end, start_utc, end_utc


def admin_redirect_url(
    notice: str,
    status_filter: str = "all",
    room_filter: str = "",
    week_filter: str = "",
    q_filter: str = "",
) -> str:
    params: dict[str, str] = {"notice": notice}
    if status_filter in ADMIN_STATUS_FILTERS and status_filter != "all":
        params["status"] = status_filter
    if room_filter.isascii() and room_filter.isdecimal():
        params["room_id"] = room_filter
    if week_filter:
        try:
            date.fromisoformat(week_filter)
            params["week"] = week_filter
        except ValueError:
            pass
    if q_filter.strip():
        params["q"] = q_filter.strip()
    return f"/bookings/admin?{urlencode(params)}"


def matches_admin_search(
    query_lower: str,
    booking: Booking,
    room: Room,
    applicant: User,
    equipment_names: list[str],
) -> bool:
    if not query_lower:
        return True
    haystacks = (
        applicant.display_name,
        applicant.email,
        room.code,
        room.name,
        booking.purpose or "",
        booking.review_note or "",
        booking.return_note or "",
        *equipment_names,
    )
    return any(query_lower in value.lower() for value in haystacks)


def render_admin_overview(
    request: Request,
    user: User,
    db: Db,
    *,
    status: str = "all",
    room_id: str | None = None,
    week: str | None = None,
    q: str = "",
    notice: str | None = None,
    error: str | None = None,
    status_code: int = 200,
):
    expire_uncollected_bookings(db)
    status_filter = status if status in ADMIN_STATUS_FILTERS else "all"
    selected_room_id: int | None = None
    if room_id and room_id.isascii() and room_id.isdecimal():
        selected_room_id = int(room_id)

    selected_week: date | None = None
    if week:
        try:
            selected_week = date.fromisoformat(week)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="週次日期格式無效") from exc

    search_query = q.strip()
    search_lower = search_query.lower()

    rooms = db.scalars(
        select(Room).where(Room.active.is_(True)).order_by(Room.floor, Room.code)
    ).all()
    shared_equipment = db.scalars(
        select(Equipment)
        .where(Equipment.code != KEY_EQUIPMENT_CODE)
        .order_by(Equipment.id)
    ).all()

    Reviewer = aliased(User)
    query = (
        select(Booking, Room, User, Reviewer)
        .join(Room, Booking.room_id == Room.id)
        .join(User, Booking.requester_id == User.id)
        .outerjoin(Reviewer, Booking.reviewed_by_id == Reviewer.id)
    )

    if selected_room_id is not None:
        query = query.where(Booking.room_id == selected_room_id)

    week_start: date | None = None
    week_end: date | None = None
    if selected_week is not None:
        _, week_start, week_end, start_utc, end_utc = parse_week_bounds(selected_week)
        query = query.where(Booking.starts_at < end_utc, Booking.ends_at > start_utc)

    results = db.execute(
        query.order_by(Booking.starts_at.desc(), Booking.id.desc())
    ).all()

    equipment_by_booking = load_equipment_by_booking(
        db, [booking.id for booking, *_ in results]
    )

    now = datetime.now(TAIPEI)
    counts = {
        "pending": 0,
        "approved": 0,
        "checked_out": 0,
        "overdue": 0,
    }

    filtered_results = []
    for booking, room, applicant, reviewer in results:
        equipment_names = equipment_by_booking[booking.id]
        if not matches_admin_search(search_lower, booking, room, applicant, equipment_names):
            continue

        display_status, status_slug = get_booking_status(booking, now)
        if booking.status == "pending":
            counts["pending"] += 1
        elif booking.status == "approved":
            counts["approved"] += 1
        elif booking.status == "checked_out":
            counts["checked_out"] += 1
            if status_slug == "overdue":
                counts["overdue"] += 1

        if status_filter == "all":
            matched = True
        elif status_filter == "overdue":
            matched = status_slug == "overdue"
        elif status_filter == "rejected":
            matched = booking.status in ("rejected", "expired")
        else:
            matched = booking.status == status_filter

        if matched:
            filtered_results.append(
                (booking, room, applicant, reviewer, equipment_names, display_status, status_slug)
            )

    filtered_results.sort(key=lambda result: ADMIN_PRIORITY.get(result[6], 9))

    booking_rows = [
        {
            "booking": booking,
            "room": room,
            "applicant": applicant,
            "reviewer": reviewer,
            "starts_at": to_taipei(booking.starts_at),
            "ends_at": to_taipei(booking.ends_at),
            "reviewed_at": to_taipei(booking.reviewed_at) if booking.reviewed_at else None,
            "checked_out_at": to_taipei(booking.checked_out_at) if booking.checked_out_at else None,
            "returned_at": to_taipei(booking.returned_at) if booking.returned_at else None,
            "equipment_names": equipment_names,
            "display_status": display_status,
            "status_class": status_slug,
        }
        for booking, room, applicant, reviewer, equipment_names, display_status, status_slug in filtered_results
    ]

    _, _, _, inventory_start, inventory_end = parse_week_bounds(selected_week)

    return templates.TemplateResponse(
        request,
        "bookings/admin_overview.html",
        {
            "user": user,
            "rooms": rooms,
            "shared_equipment": shared_equipment,
            "equipment_overview": equipment_overview(db, inventory_start, inventory_end),
            "booking_rows": booking_rows,
            "counts": counts,
            "pending_count": pending_booking_count(db, user),
            "status_filter": status_filter,
            "selected_room_id": selected_room_id,
            "selected_week": selected_week,
            "search_query": search_query,
            "week_start": week_start,
            "week_end": week_end - timedelta(days=1) if week_end else None,
            "notice_message": ADMIN_NOTICES.get(notice or "", ""),
            "error_message": error or "",
        },
        status_code=status_code,
    )


def admin_action_error(
    request: Request,
    user: User,
    db: Db,
    message: str,
    status_code: int,
    status_filter: str,
    room_filter: str,
    week_filter: str,
    q_filter: str,
    return_to: str = "",
):
    """管理員操作失敗時留在借用管理頁，並在頁面上方顯示原因（不顯示 JSON 錯誤頁）"""
    db.rollback()
    if return_to == "conflicts":
        return render_admin_conflicts(request, user, db, error=message, status_code=status_code)
    return render_admin_overview(
        request,
        user,
        db,
        status=status_filter,
        room_id=room_filter or None,
        week=week_filter or None,
        q=q_filter,
        error=message,
        status_code=status_code,
    )


@router.get("/bookings")
def booking_index(request: Request, user: CurrentUser, db: Db):
    room = db.scalar(
        select(Room)
        .where(Room.active.is_(True), Room.bookable.is_(True))
        .order_by(Room.floor, Room.code)
        .limit(1)
    )
    if room is not None:
        return RedirectResponse(url=f"/bookings/{room.id}", status_code=303)
    return templates.TemplateResponse(
        request,
        "bookings/empty.html",
        {
            "user": user,
            "pending_count": pending_booking_count(db, user),
        },
    )


@router.get("/bookings/equipment-availability")
def equipment_availability(
    _user: CurrentUser,
    db: Db,
    booking_date: date,
    start_time: time,
    end_time: time,
):
    if start_time >= end_time:
        raise HTTPException(status_code=400, detail="結束時間必須晚於開始時間")
    if not 1900 <= booking_date.year <= 9998:
        raise HTTPException(status_code=422, detail="日期超出可用範圍")
    starts_at = datetime.combine(booking_date, start_time, tzinfo=TAIPEI).astimezone(timezone.utc)
    ends_at = datetime.combine(booking_date, end_time, tzinfo=TAIPEI).astimezone(timezone.utc)
    return {"items": get_equipment_availability(db, starts_at, ends_at)}


@router.get("/bookings/admin")
def booking_admin_overview(
    request: Request,
    user: Admin,
    db: Db,
    status: str = "all",
    room_id: str | None = None,
    week: str | None = None,
    q: str = "",
    notice: str | None = None,
):
    return render_admin_overview(
        request,
        user,
        db,
        status=status,
        room_id=room_id,
        week=week,
        q=q,
        notice=notice,
    )


@router.get("/bookings/admin/conflicts")
def booking_admin_conflicts(request: Request, user: Admin, db: Db, notice: str | None = None):
    return render_admin_conflicts(request, user, db, notice=notice)


@router.post("/bookings/admin/equipment/{equipment_id:int}/quantity")
def admin_update_equipment_quantity(
    request: Request,
    equipment_id: int,
    user: Admin,
    db: Db,
    csrf_token: str = Form(...),
    total_quantity: int = Form(...),
    status_filter: str = Form(default="all"),
    room_filter: str = Form(default=""),
    week_filter: str = Form(default=""),
    q_filter: str = Form(default=""),
):
    verify_csrf(request, csrf_token)
    equipment = db.get(Equipment, equipment_id)
    if equipment is None:
        raise HTTPException(status_code=404, detail="找不到此物品")
    if is_mandatory_key(equipment):
        raise HTTPException(status_code=400, detail="教室鑰匙隨教室固定提供，不需設定庫存數量")
    if not 1 <= total_quantity <= 999:
        return render_admin_overview(
            request,
            user,
            db,
            status=status_filter,
            room_id=room_filter or None,
            week=week_filter or None,
            q=q_filter,
            error="設備總庫存數量必須介於 1 到 999 之間。",
            status_code=400,
        )

    equipment.total_quantity = total_quantity
    db.commit()
    return RedirectResponse(
        url=admin_redirect_url("equipment_updated", status_filter, room_filter, week_filter, q_filter),
        status_code=303,
    )


@router.post("/bookings/admin/{booking_id:int}/approve")
def booking_approve(
    request: Request,
    booking_id: int,
    user: Admin,
    db: Db,
    csrf_token: str = Form(...),
    review_note: str = Form(default=""),
    status_filter: str = Form(default="all"),
    room_filter: str = Form(default=""),
    week_filter: str = Form(default=""),
    q_filter: str = Form(default=""),
    force: str = Form(default=""),
    return_to: str = Form(default=""),
):
    verify_csrf(request, csrf_token)

    def error(message: str, code: int):
        return admin_action_error(request, user, db, message, code, status_filter, room_filter,
                                  week_filter, q_filter, return_to)

    booking = db.get(Booking, booking_id)
    if booking is None:
        return error("找不到這筆借用申請，請重新整理頁面。", 404)
    room = lock_room(db, booking.room_id)
    if room is None or not room.active or not room.bookable:
        return error("這間教室已停用或不開放借用，無法核准。請改按「退件」並填寫原因。", 409)
    db.refresh(booking)
    if booking.status != "pending":
        return error("只有審核中的申請可以核准，請重新整理頁面。", 400)
    if db.scalar(confirmed_courses(booking.room_id, booking.starts_at, booking.ends_at).limit(1)) is not None:
        return error("此時段已有已確認的排課，無法核准。請改按「退件」並填寫原因。", 409)

    conflicts = [
        other for other in overlapping_bookings(db, booking.room_id, booking.starts_at, booking.ends_at, booking.id)
        if other.status in ("approved", "checked_out")
    ]
    if conflicts and force != "1":
        return error("此時段已有已核准或借用中的紀錄，無法核准。請改按「退件」並填寫原因，或到「衝突名單」確認後仍要通過。", 400)

    booking.status = "approved"
    booking.review_note = review_note.strip() or None
    booking.reviewed_by_id = user.id
    booking.reviewed_at = datetime.now(timezone.utc)
    db.commit()

    notice = "approved_conflict" if conflicts else "approved"
    if return_to == "conflicts":
        return RedirectResponse(url=f"/bookings/admin/conflicts?notice={notice}", status_code=303)
    return RedirectResponse(
        url=admin_redirect_url(notice, status_filter, room_filter, week_filter, q_filter),
        status_code=303,
    )


@router.post("/bookings/admin/{booking_id:int}/reject")
def booking_reject(
    request: Request,
    booking_id: int,
    user: Admin,
    db: Db,
    csrf_token: str = Form(...),
    review_note: str = Form(default=""),
    status_filter: str = Form(default="all"),
    room_filter: str = Form(default=""),
    week_filter: str = Form(default=""),
    q_filter: str = Form(default=""),
    return_to: str = Form(default=""),
):
    verify_csrf(request, csrf_token)
    booking = db.get(Booking, booking_id)
    if booking is None:
        return admin_action_error(request, user, db, "找不到這筆借用申請，請重新整理頁面。", 404, status_filter, room_filter, week_filter, q_filter, return_to)
    if booking.status != "pending":
        return admin_action_error(request, user, db, "只有審核中的申請可以退件，請重新整理頁面。", 400, status_filter, room_filter, week_filter, q_filter, return_to)

    note = review_note.strip()
    if not note:
        return admin_action_error(
            request, user, db, "退件時必須填寫審核說明，讓申請人了解退回原因。", 400,
            status_filter, room_filter, week_filter, q_filter, return_to,
        )

    booking.status = "rejected"
    booking.review_note = note
    booking.reviewed_by_id = user.id
    booking.reviewed_at = datetime.now(timezone.utc)
    db.commit()

    if return_to == "conflicts":
        return RedirectResponse(url="/bookings/admin/conflicts?notice=rejected", status_code=303)
    return RedirectResponse(
        url=admin_redirect_url("rejected", status_filter, room_filter, week_filter, q_filter),
        status_code=303,
    )


@router.post("/bookings/admin/{booking_id:int}/checkout")
def booking_checkout(
    request: Request,
    booking_id: int,
    user: Admin,
    db: Db,
    csrf_token: str = Form(...),
    status_filter: str = Form(default="all"),
    room_filter: str = Form(default=""),
    week_filter: str = Form(default=""),
    q_filter: str = Form(default=""),
):
    verify_csrf(request, csrf_token)
    expire_uncollected_bookings(db)
    booking = db.get(Booking, booking_id)
    if booking is None:
        return admin_action_error(request, user, db, "找不到這筆借用申請，請重新整理頁面。", 404, status_filter, room_filter, week_filter, q_filter)
    if booking.status != "approved":
        return admin_action_error(request, user, db, "只有已核准的借用可以註記借出，請重新整理頁面。", 400, status_filter, room_filter, week_filter, q_filter)

    booking.status = "checked_out"
    booking.checked_out_at = datetime.now(timezone.utc)
    db.commit()

    return RedirectResponse(
        url=admin_redirect_url("checked_out", status_filter, room_filter, week_filter, q_filter),
        status_code=303,
    )


@router.post("/bookings/admin/{booking_id:int}/return")
def booking_return(
    request: Request,
    booking_id: int,
    user: Admin,
    db: Db,
    csrf_token: str = Form(...),
    return_note: str = Form(default=""),
    status_filter: str = Form(default="all"),
    room_filter: str = Form(default=""),
    week_filter: str = Form(default=""),
    q_filter: str = Form(default=""),
):
    verify_csrf(request, csrf_token)
    booking = db.get(Booking, booking_id)
    if booking is None:
        return admin_action_error(request, user, db, "找不到這筆借用申請，請重新整理頁面。", 404, status_filter, room_filter, week_filter, q_filter)
    if booking.status != "checked_out":
        return admin_action_error(request, user, db, "只有借用中的紀錄可以註記歸還，請重新整理頁面。", 400, status_filter, room_filter, week_filter, q_filter)

    booking.status = "returned"
    booking.returned_at = datetime.now(timezone.utc)
    booking.return_note = return_note.strip() or None
    db.commit()

    return RedirectResponse(
        url=admin_redirect_url("returned", status_filter, room_filter, week_filter, q_filter),
        status_code=303,
    )


@router.post("/bookings/admin/{booking_id:int}/delete")
def booking_delete(
    request: Request,
    booking_id: int,
    user: Admin,
    db: Db,
    csrf_token: str = Form(...),
    status_filter: str = Form(default="all"),
    room_filter: str = Form(default=""),
    week_filter: str = Form(default=""),
    q_filter: str = Form(default=""),
):
    verify_csrf(request, csrf_token)
    booking = db.get(Booking, booking_id)
    if booking is None:
        return admin_action_error(request, user, db, "找不到這筆借用紀錄，可能已被刪除，請重新整理頁面。", 404, status_filter, room_filter, week_filter, q_filter)

    db.execute(delete(BookingItem).where(BookingItem.booking_id == booking.id))
    db.delete(booking)
    db.commit()
    return RedirectResponse(
        url=admin_redirect_url("deleted", status_filter, room_filter, week_filter, q_filter),
        status_code=303,
    )


@router.get("/bookings/mine")
def booking_mine(request: Request, user: CurrentUser, db: Db):
    expire_uncollected_bookings(db)
    Reviewer = aliased(User)
    rows = db.execute(
        select(Booking, Room, Reviewer)
        .join(Room, Booking.room_id == Room.id)
        .outerjoin(Reviewer, Booking.reviewed_by_id == Reviewer.id)
        .where(Booking.requester_id == user.id)
        .order_by(Booking.starts_at.desc(), Booking.id.desc())
    ).all()

    equipment_by_booking = load_equipment_by_booking(
        db, [booking.id for booking, _room, _reviewer in rows]
    )

    now = datetime.now(TAIPEI)
    booking_rows = []
    for booking, room, reviewer in rows:
        display_status, status_slug = get_booking_status(booking, now)
        booking_rows.append({
            "booking": booking,
            "room": room,
            "reviewer": reviewer,
            "equipment_names": equipment_by_booking[booking.id],
            "display_status": display_status,
            "status_slug": status_slug,
            "starts_at": to_taipei(booking.starts_at),
            "ends_at": to_taipei(booking.ends_at),
            "reviewed_at": to_taipei(booking.reviewed_at) if booking.reviewed_at else None,
            "checked_out_at": to_taipei(booking.checked_out_at) if booking.checked_out_at else None,
            "returned_at": to_taipei(booking.returned_at) if booking.returned_at else None,
        })

    return templates.TemplateResponse(
        request,
        "bookings/mine.html",
        {
            "user": user,
            "booking_rows": booking_rows,
            "pending_count": pending_booking_count(db, user),
        },
    )


@router.get("/bookings/{room_id:int}")
def booking_week(
    request: Request,
    room_id: int,
    user: CurrentUser,
    db: Db,
    week: date | None = None,
):
    expire_uncollected_bookings(db)
    room = db.get(Room, room_id)
    if room is None or not room.active or not room.bookable:
        raise HTTPException(status_code=404, detail="找不到可借用的教室")

    rooms = db.scalars(
        select(Room).where(Room.active.is_(True), Room.bookable.is_(True)).order_by(Room.floor, Room.code)
    ).all()
    equipment_list = db.scalars(select(Equipment).order_by(Equipment.id)).all()

    today, week_start, week_end, week_start_utc, week_end_utc = parse_week_bounds(week)
    is_admin = user.role == "admin"
    calendar_days = [week_start + timedelta(days=i) for i in range(7)]
    start_utc, end_utc = week_start_utc, week_end_utc

    bookings = db.scalars(
        select(Booking)
        .where(
            Booking.room_id == room_id,
            Booking.starts_at < end_utc,
            Booking.ends_at > start_utc,
            Booking.status.in_(CALENDAR_BOOKING_STATUSES),
        )
        .order_by(Booking.starts_at)
    ).all()

    courses = [
        (to_taipei(course.starts_at), to_taipei(course.ends_at))
        for course in db.scalars(confirmed_courses(room_id, start_utc, end_utc))
    ]
    now = datetime.now(TAIPEI)
    admin_details: dict[int, dict] = {}
    if is_admin and bookings:
        person_ids = {booking.requester_id for booking in bookings}
        person_ids.update(booking.reviewed_by_id for booking in bookings if booking.reviewed_by_id)
        people = {
            person.id: person
            for person in db.scalars(select(User).where(User.id.in_(person_ids))).all()
        }
        equipment_by_booking = load_equipment_by_booking(db, [booking.id for booking in bookings])
        for booking in bookings:
            applicant = people.get(booking.requester_id)
            reviewer = people.get(booking.reviewed_by_id) if booking.reviewed_by_id else None
            display_status, status_slug = get_booking_status(booking, now)
            admin_details[booking.id] = {
                "applicant_name": applicant.display_name if applicant else "未知申請人",
                "applicant_email": applicant.email if applicant else "",
                "purpose": booking.purpose or "未填寫",
                "equipment_names": equipment_by_booking.get(booking.id, []),
                "reviewer_name": reviewer.display_name if reviewer else "",
                "review_note": booking.review_note or "",
                "display_status": display_status,
                "status_slug": status_slug,
            }
    calendar_columns = []

    for day in calendar_days:
        day_start = datetime.combine(day, time.min, tzinfo=TAIPEI)
        opening_time = day_start.replace(hour=OPENING_HOUR)
        closing_time = day_start.replace(hour=CLOSING_HOUR)

        day_bookings = []
        for booking in bookings:
            starts_at = to_taipei(booking.starts_at)
            ends_at = to_taipei(booking.ends_at)

            if starts_at >= closing_time or ends_at <= opening_time:
                continue

            visible_start = max(starts_at, opening_time)
            visible_end = min(ends_at, closing_time)
            if visible_start >= visible_end:
                continue

            details = admin_details.get(booking.id, {})
            if is_admin:
                display_status = details["display_status"]
            elif booking.status == "pending":
                display_status = "審核中"
            elif booking.status == "checked_out" and ends_at < now:
                display_status = "尚未歸還"
            elif booking.status == "returned":
                display_status = "已歸還"
            else:
                display_status = "已借用"

            top_px = (visible_start - opening_time).total_seconds() / 60
            height_px = (visible_end - visible_start).total_seconds() / 60

            day_bookings.append({
                "id": booking.id,
                "top_px": round(top_px, 2),
                "height_px": round(height_px, 2),
                "starts_at": visible_start,
                "ends_at": visible_end,
                "display_status": display_status,
                "status": booking.status,
                **details,
            })

        course_blocks = []
        for start, end in courses:
            visible_start = max(start, opening_time)
            visible_end = min(end, closing_time)
            if visible_start < visible_end:
                course_blocks.append({
                    "starts_at": visible_start,
                    "ends_at": visible_end,
                    "top_px": (visible_start - opening_time).total_seconds() / 60,
                    "height_px": (visible_end - visible_start).total_seconds() / 60,
                })

        calendar_columns.append({"day": day, "bookings": day_bookings, "courses": course_blocks})

    return templates.TemplateResponse(
        request,
        "bookings/week.html",
        {
            "room": room,
            "rooms": rooms,
            "user": user,
            "equipment_list": equipment_list,
            "key_code": KEY_EQUIPMENT_CODE,
            "equipment_overview": equipment_overview(db, week_start_utc, week_end_utc),
            "today": today,
            "week_start": week_start,
            "week_end": week_end - timedelta(days=1),
            "calendar_days": calendar_days,
            "calendar_columns": calendar_columns,
            "is_admin": is_admin,
            "hour_marks": range(OPENING_HOUR, CLOSING_HOUR + 1),
            "bookable_periods": [(code, clock(start), clock(end)) for code, start, end in BOOKABLE_PERIODS],
            "previous_week": week_start - timedelta(days=7),
            "next_week": week_start + timedelta(days=7),
            "current_week": today - timedelta(days=today.weekday()),
            "submitted": request.query_params.get("submitted") == "1",
            "auto_approved": request.query_params.get("auto_approved") == "1",
            "conflict_submitted": request.query_params.get("conflict") == "1",
            "pending_count": pending_booking_count(db, user),
        },
    )


@router.post("/bookings/{room_id:int}/apply")
async def booking_apply(
    request: Request,
    room_id: int,
    user: CurrentUser,
    db: Db,
    csrf_token: str = Form(...),
    booking_date: date = Form(...),
    start_time: time = Form(...),
    end_time: time = Form(...),
    purpose: str = Form(...),
    force: str = Form(default=""),
):
    modal_request = request.headers.get("x-requested-with") == "XMLHttpRequest"
    verify_csrf(request, csrf_token)
    form_data = await request.form()
    room = lock_room(db, room_id)
    if room is None or not room.active or not room.bookable:
        raise HTTPException(status_code=404, detail="找不到可借用的教室")
    equipment_list = db.scalars(select(Equipment).order_by(Equipment.id)).all()
    equipment_by_id = {eq.id: eq for eq in equipment_list}

    parsed_quantities: dict[int, int] = {}
    checkbox_ids: set[int] = set()
    invalid_qty = False

    for raw_id in form_data.getlist("equipment_ids"):
        raw_str = str(raw_id)
        if not raw_str.isascii() or not raw_str.isdecimal():
            invalid_qty = True
            break
        eid = int(raw_str)
        if eid not in equipment_by_id:
            invalid_qty = True
            break
        checkbox_ids.add(eid)

    for eq in equipment_list:
        if is_mandatory_key(eq):
            parsed_quantities[eq.id] = 1
            continue
        raw_qty = form_data.get(f"qty_{eq.id}")
        if raw_qty is not None and str(raw_qty).strip() != "":
            qty_str = str(raw_qty).strip()
            if not qty_str.isascii() or not qty_str.isdecimal():
                invalid_qty = True
                break
            qty = int(qty_str)
        elif eq.id in checkbox_ids:
            qty = 1
        else:
            qty = 0
        if qty > 0:
            parsed_quantities[eq.id] = qty

    def fail(message: str):
        return JSONResponse({"error": message}, status_code=400)

    if invalid_qty:
        return fail("設備資料或數量格式有誤，請重新選擇")

    now = datetime.now(TAIPEI)
    today = now.date()
    if booking_date < today:
        return fail("不能申請今日以前的日期")
    if start_time >= end_time:
        return fail("結束時間必須晚於開始時間")
    if start_time.strftime("%H:%M") not in PERIOD_STARTS or end_time.strftime("%H:%M") not in PERIOD_ENDS:
        return fail("請依上課節次選擇借用時間（08:10～17:20）")
    if not purpose.strip():
        return fail("請填寫借用用途")

    starts_at_local = datetime.combine(booking_date, start_time, tzinfo=TAIPEI)
    if starts_at_local <= now:
        return fail("不能申請已過去的時段")

    starts_at = starts_at_local.astimezone(timezone.utc)
    ends_at = datetime.combine(booking_date, end_time, tzinfo=TAIPEI).astimezone(timezone.utc)

    if db.scalar(confirmed_courses(room_id, starts_at, ends_at).limit(1)) is not None:
        return fail("此時段已有已確認排課，請選擇其他時間")

    conflicts = overlapping_bookings(db, room_id, starts_at, ends_at)
    if conflicts and force != "1":
        # 已有借用：先彈窗詢問，使用者仍要申請的話會帶 force=1 重新送出
        return JSONResponse({
            "conflict": True,
            "error": f"這個時段已經有借用（{conflict_summary(conflicts)}）。仍要申請嗎？\n"
                     "仍然申請的話，會送出為「審核中」並列入管理員的衝突名單，由管理員決定通過或不通過。",
        }, status_code=409)

    availability = {item["id"]: item for item in get_equipment_availability(db, starts_at, ends_at)}
    for eid, qty in parsed_quantities.items():
        info = availability.get(eid)
        if info is None:
            return fail("設備資料有誤，請重新選擇")
        if not info["mandatory"] and qty > info["remaining_quantity"]:
            return fail(
                f"「{info['name']}」在該時段僅剩 {info['remaining_quantity']} 個，無法借用 {qty} 個"
            )

    now_utc = datetime.now(timezone.utc)
    is_admin = user.role == "admin"
    booking = Booking(
        room_id=room_id,
        requester_id=user.id,
        starts_at=starts_at,
        ends_at=ends_at,
        # 管理員自己的申請預設自動通過；但時段已有借用時改為審核中，交給衝突名單處理
        status="approved" if is_admin and not conflicts else "pending",
        purpose=purpose.strip(),
        reviewed_by_id=user.id if is_admin and not conflicts else None,
        reviewed_at=now_utc if is_admin and not conflicts else None,
        review_note="管理員申請自動通過" if is_admin and not conflicts else None,
    )
    db.add(booking)
    db.flush()

    for eid, qty in parsed_quantities.items():
        db.add(BookingItem(booking_id=booking.id, equipment_id=eid, quantity=qty))

    db.commit()

    redirect_url = f"/bookings/{room_id}?week={booking_date}&submitted=1"
    if is_admin and not conflicts:
        redirect_url += "&auto_approved=1"
    if conflicts:
        redirect_url += "&conflict=1"
    if modal_request:
        return JSONResponse({"redirect_url": redirect_url})
    return RedirectResponse(url=redirect_url, status_code=303)
