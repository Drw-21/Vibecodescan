import uuid
from datetime import UTC, date, datetime, time, timedelta

from pydantic import AwareDatetime, Field
from sqlalchemy import select

from app.core.context import Context
from app.core.errors import Conflict, NotFound, RuleViolation
from app.core.ids import new_id
from app.core.schemas import Input, Output
from app.modules.audit.service import record
from app.modules.employees.models import Attendance, Employee
from app.modules.members.service import list_members
from app.modules.organizations.service import get_branch, get_organization

LONGEST_SHIFT = timedelta(hours=24)


class EmployeeInput(Input):
    full_name: str = Field(min_length=1, max_length=200)
    job_title: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=50)
    branch_id: uuid.UUID
    membership_id: uuid.UUID | None = None
    started_on: date | None = None
    ended_on: date | None = None
    note: str | None = Field(default=None, max_length=1000)


class EmployeeOutput(Output):
    id: uuid.UUID
    full_name: str
    job_title: str | None
    phone: str | None
    branch_id: uuid.UUID
    membership_id: uuid.UUID | None
    started_on: date | None
    ended_on: date | None
    note: str | None


class ClockInput(Input):
    branch_id: uuid.UUID


class AttendanceCorrection(Input):
    started_at: AwareDatetime
    ended_at: AwareDatetime | None
    reason: str = Field(min_length=3, max_length=500)


class AttendanceOutput(Output):
    id: uuid.UUID
    employee_id: uuid.UUID
    employee_name: str
    branch_id: uuid.UUID
    started_at: datetime
    ended_at: datetime | None
    is_corrected: bool


class MyAttendance(Output):
    # False when attendance is off, or this person has no employee record.
    is_available: bool
    current: AttendanceOutput | None


def list_employees(ctx: Context) -> list[Employee]:
    query = select(Employee).where(Employee.organization_id == ctx.organization_id)
    if ctx.branch_ids is not None:
        query = query.where(Employee.branch_id.in_(ctx.branch_ids))
    return list(ctx.db.scalars(query.order_by(Employee.full_name)))


def save_employee(
    ctx: Context, data: EmployeeInput, employee_id: uuid.UUID | None = None
) -> Employee:
    get_branch(ctx, data.branch_id)
    if data.started_on and data.ended_on and data.ended_on < data.started_on:
        raise RuleViolation("The last day is before the first day.")
    if data.membership_id and not list_members(ctx, data.membership_id):
        raise NotFound("Staff account not found.")
    if employee_id is None:
        employee = Employee(id=new_id(), organization_id=ctx.organization_id)
        ctx.db.add(employee)
    else:
        employee = _employee(ctx, employee_id)
        ctx.require_branch(employee.branch_id)
    for name, value in data.model_dump().items():
        setattr(employee, name, value)
    ctx.db.flush()
    record(
        ctx,
        "employee.created" if employee_id is None else "employee.updated",
        "employee",
        employee.id,
    )
    return employee


def _employee(ctx: Context, employee_id: uuid.UUID) -> Employee:
    employee = ctx.db.scalar(
        select(Employee).where(
            Employee.organization_id == ctx.organization_id, Employee.id == employee_id
        )
    )
    if employee is None:
        raise NotFound("Employee not found.")
    return employee


# ---- Attendance ----


def _me(ctx: Context) -> Employee | None:
    if not get_organization(ctx).attendance_enabled:
        return None
    return ctx.db.scalar(
        select(Employee).where(
            Employee.organization_id == ctx.organization_id,
            Employee.membership_id == ctx.membership_id,
            Employee.ended_on.is_(None),
        )
    )


def _current(ctx: Context, employee: Employee) -> Attendance | None:
    return ctx.db.scalar(
        select(Attendance)
        .where(
            Attendance.organization_id == ctx.organization_id,
            Attendance.employee_id == employee.id,
            Attendance.ended_at.is_(None),
        )
        .with_for_update()
    )


def _describe(row: Attendance, name: str) -> AttendanceOutput:
    fields = {
        field: getattr(row, field)
        for field in AttendanceOutput.model_fields
        if field != "employee_name"
    }
    return AttendanceOutput(**fields, employee_name=name)


def my_attendance(ctx: Context) -> MyAttendance:
    me = _me(ctx)
    current = _current(ctx, me) if me else None
    return MyAttendance(
        is_available=me is not None,
        current=_describe(current, me.full_name) if me and current else None,
    )


def clock_in(ctx: Context, data: ClockInput) -> MyAttendance:
    get_branch(ctx, data.branch_id)
    me = _me(ctx)
    if me is None:
        raise RuleViolation("Attendance is not set up for you.", code="attendance_off")
    if _current(ctx, me):
        raise Conflict("You already started work.", code="already_started")
    ctx.db.add(
        Attendance(
            organization_id=ctx.organization_id,
            employee_id=me.id,
            branch_id=data.branch_id,
            started_at=datetime.now(UTC),
        )
    )
    ctx.db.flush()
    return my_attendance(ctx)


def clock_out(ctx: Context) -> MyAttendance:
    me = _me(ctx)
    current = _current(ctx, me) if me else None
    if current is None:
        raise Conflict("You have not started work.", code="not_started")
    current.ended_at = datetime.now(UTC)
    ctx.db.flush()
    return my_attendance(ctx)


def list_attendance(ctx: Context, since: date, until: date) -> list[AttendanceOutput]:
    start = datetime.combine(since, time(0), ctx.timezone)
    end = datetime.combine(until + timedelta(days=1), time(0), ctx.timezone)
    query = (
        select(Attendance, Employee.full_name)
        .join(
            Employee,
            (Employee.organization_id == Attendance.organization_id)
            & (Employee.id == Attendance.employee_id),
        )
        .where(
            Attendance.organization_id == ctx.organization_id,
            Attendance.started_at >= start,
            Attendance.started_at < end,
        )
    )
    if ctx.branch_ids is not None:
        query = query.where(Attendance.branch_id.in_(ctx.branch_ids))
    rows = ctx.db.execute(query.order_by(Attendance.started_at.desc()).limit(2000))
    return [_describe(row, name) for row, name in rows]


def correct_attendance(
    ctx: Context, attendance_id: uuid.UUID, data: AttendanceCorrection
) -> AttendanceOutput:
    row = ctx.db.scalar(
        select(Attendance)
        .where(Attendance.organization_id == ctx.organization_id, Attendance.id == attendance_id)
        .with_for_update()
    )
    if row is None:
        raise NotFound("Attendance not found.")
    ctx.require_branch(row.branch_id)
    now = datetime.now(UTC)
    end = data.ended_at or now
    if end > now or data.started_at >= end or end - data.started_at > LONGEST_SHIFT:
        raise RuleViolation("Check the times. A working day can be at most 24 hours.")
    record(
        ctx,
        "attendance.corrected",
        "attendance",
        row.id,
        reason=data.reason,
        before=[row.started_at, row.ended_at],
        after=[data.started_at, data.ended_at],
    )
    row.started_at, row.ended_at, row.is_corrected = data.started_at, data.ended_at, True
    ctx.db.flush()
    return _describe(row, _employee(ctx, row.employee_id).full_name)
