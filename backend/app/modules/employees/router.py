import uuid
from datetime import date

from fastapi import APIRouter

from app.api.dependencies import AnyMember, allowed
from app.core.context import Context
from app.core.permissions import Permission
from app.modules.employees import service
from app.modules.employees.service import (
    AttendanceCorrection,
    AttendanceOutput,
    ClockInput,
    EmployeeInput,
    EmployeeOutput,
    MyAttendance,
)

router = APIRouter(prefix="/organizations/{organization_id}", tags=["Employees"])
VIEW = Permission.EMPLOYEES_VIEW
MANAGE = Permission.EMPLOYEES_MANAGE


@router.get("/employees")
def list_employees(ctx: Context = allowed(VIEW)) -> list[EmployeeOutput]:
    return [EmployeeOutput.model_validate(item) for item in service.list_employees(ctx)]


@router.post("/employees", status_code=201)
def create_employee(data: EmployeeInput, ctx: Context = allowed(MANAGE)) -> EmployeeOutput:
    return EmployeeOutput.model_validate(service.save_employee(ctx, data))


@router.put("/employees/{employee_id}")
def update_employee(
    employee_id: uuid.UUID, data: EmployeeInput, ctx: Context = allowed(MANAGE)
) -> EmployeeOutput:
    return EmployeeOutput.model_validate(service.save_employee(ctx, data, employee_id))


@router.get("/attendance")
def list_attendance(
    since: date, until: date, ctx: Context = allowed(VIEW)
) -> list[AttendanceOutput]:
    return service.list_attendance(ctx, since, until)


@router.patch("/attendance/{attendance_id}")
def correct_attendance(
    attendance_id: uuid.UUID, data: AttendanceCorrection, ctx: Context = allowed(MANAGE)
) -> AttendanceOutput:
    return service.correct_attendance(ctx, attendance_id, data)


@router.get("/me/attendance")
def my_attendance(ctx: AnyMember) -> MyAttendance:
    return service.my_attendance(ctx)


@router.post("/me/attendance/start")
def clock_in(data: ClockInput, ctx: AnyMember) -> MyAttendance:
    return service.clock_in(ctx, data)


@router.post("/me/attendance/stop")
def clock_out(ctx: AnyMember) -> MyAttendance:
    return service.clock_out(ctx)
