"""Dashboard and reporting endpoints (read-only aggregations)."""
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, require_roles
from app.core.roles import Role
from app.db.session import get_db
from app.models.catalog import Product
from app.models.org import Staff
from app.models.sales import Customer, Invoice, Order, Return
from app.repositories.repos import (
    InvoiceRepository,
    PaymentRepository,
    ProductRepository,
)
from app.schemas.transactions import (
    BranchManagerDashboard,
    ManagerRevenuePerformance,
    PaymentMethodSummary,
    RevenueReport,
    SalesManagerDashboard,
    SalesPersonDashboard,
    StaffReportDTO,
)

router = APIRouter(tags=["dashboards-reports"])
MAX_REPORT_DAYS = 90


async def _scalar(db, stmt) -> int:
    return int((await db.execute(stmt)).scalar_one() or 0)


async def _revenue(db, condition) -> Decimal:
    stmt = select(
        func.coalesce(func.sum(Invoice.taxable_value + Invoice.cgst + Invoice.sgst + Invoice.igst), 0)
    ).where(condition)
    return Decimal(str((await db.execute(stmt)).scalar_one()))


def _invoice_total():
    return Invoice.taxable_value + Invoice.cgst + Invoice.sgst + Invoice.igst


def _zero(value) -> Decimal:
    return Decimal(str(value or 0))


def _initials(name: str) -> str:
    parts = [part for part in name.strip().split() if part]
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0][:2].upper()
    return f"{parts[0][0]}{parts[-1][0]}".upper()


def _resolve_report_range(start_date: date | None, end_date: date | None) -> tuple[date, date]:
    resolved_end = end_date or date.today()
    resolved_start = start_date or (resolved_end - timedelta(days=MAX_REPORT_DAYS))
    _validate_report_range(resolved_start, resolved_end)
    return resolved_start, resolved_end


def _validate_report_range(start_date: date, end_date: date) -> None:
    if end_date < start_date:
        raise HTTPException(status_code=400, detail="endDate must be after startDate")
    if (end_date - start_date).days > MAX_REPORT_DAYS:
        raise HTTPException(status_code=400, detail=f"Report range cannot exceed {MAX_REPORT_DAYS} days")


def _staff_report_from_row(row) -> StaffReportDTO:
    total_revenue = _zero(row.total_revenue)
    total_invoices = int(row.total_invoices or 0)
    return StaffReportDTO(
        id=row.id,
        manager_id=row.manager_id,
        employee_name=row.full_name,
        employee_id=row.employee_code,
        employee_code=row.employee_code,
        full_name=row.full_name,
        phone_number=row.phone,
        phone=row.phone,
        role=row.role,
        status="active" if row.is_active else "inactive",
        active=bool(row.is_active),
        avatar_initials=_initials(row.full_name),
        total_bills=total_invoices,
        total_invoices=total_invoices,
        total_revenue=total_revenue,
    )


async def _staff_report_rows(
    db: AsyncSession,
    *,
    business_profile_id: int,
    role: str,
    start_date: date | None = None,
    end_date: date | None = None,
    manager_ids: list[int] | None = None,
    manager_id: int | None = None,
) -> list[StaffReportDTO]:
    total = _invoice_total()

    invoice_agg = (
        select(
            Invoice.staff_id.label("staff_id"),
            func.count(Invoice.id).label("total_invoices"),
            func.coalesce(func.sum(total), 0).label("total_revenue"),
        )
        .where(Invoice.is_reverse.is_(False))
        .where(Invoice.business_profile_id == business_profile_id)
    )
    if start_date is not None:
        invoice_agg = invoice_agg.where(Invoice.date >= start_date)
    if end_date is not None:
        invoice_agg = invoice_agg.where(Invoice.date <= end_date)
    invoice_agg = invoice_agg.group_by(Invoice.staff_id).subquery()

    stmt = (
        select(
            Staff.id,
            Staff.employee_code,
            Staff.full_name,
            Staff.phone,
            Staff.role,
            Staff.is_active,
            Staff.manager_id,
            func.coalesce(invoice_agg.c.total_invoices, 0).label("total_invoices"),
            func.coalesce(invoice_agg.c.total_revenue, 0).label("total_revenue"),
        )
        .outerjoin(invoice_agg, invoice_agg.c.staff_id == Staff.id)
        .where(
            Staff.business_profile_id == business_profile_id,
            Staff.role == role,
        )
    )
    if manager_id is not None:
        stmt = stmt.where(Staff.manager_id == manager_id)
    if manager_ids is not None:
        stmt = stmt.where(Staff.manager_id.in_(manager_ids))

    stmt = stmt.order_by(desc("total_revenue"), Staff.full_name)
    rows = (await db.execute(stmt)).all()
    return [_staff_report_from_row(row) for row in rows]


# ------------------------------ Dashboards ------------------------------
@router.get("/dashboard/branch-manager", response_model=BranchManagerDashboard)
async def bm_dashboard(db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(require_roles(Role.BRANCH_MANAGER))):
    today = date.today()
    return BranchManagerDashboard(
        sales_managers=await _scalar(db, select(func.count(Staff.id)).where(Staff.business_profile_id == user.business_profile_id, Staff.role == "sales_manager")),
        sales_persons=await _scalar(db, select(func.count(Staff.id)).where(Staff.business_profile_id == user.business_profile_id, Staff.role == "sales_person")),
        products=await _scalar(db, select(func.count(Product.id)).where(Product.business_profile_id == user.business_profile_id)),
        customers=await _scalar(db, select(func.count(Customer.id)).join(Staff, Staff.outlet_id == Customer.outlet_id).where(Staff.id == user.id)),
        today_sales=Decimal(await _scalar(db, select(func.count(Invoice.id)).where(Invoice.business_profile_id == user.business_profile_id, Invoice.date == today, Invoice.is_reverse.is_(False)))),
        today_revenue=await _revenue(db, (Invoice.business_profile_id == user.business_profile_id) & (Invoice.date == today) & (Invoice.is_reverse.is_(False))),
        low_stock=await _scalar(
            db,
            select(func.count(Product.id)).where(
                Product.business_profile_id == user.business_profile_id,
                Product.stock_cached <= Product.reorder_level,
            ),
        ),
        pending_orders=await _scalar(db, select(func.count(Order.id)).where(Order.business_profile_id == user.business_profile_id, Order.status == "Draft")),
    )


@router.get("/dashboard/sales-manager", response_model=SalesManagerDashboard)
async def sm_dashboard(db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(require_roles(Role.SALES_MANAGER))):
    today = date.today()
    month_start = today.replace(day=1)
    sp_ids_stmt = select(Staff.id).where(
        Staff.business_profile_id == user.business_profile_id,
        Staff.manager_id == user.id,
    )
    sp_ids = [r for r in (await db.execute(sp_ids_stmt)).scalars().all()]
    if not sp_ids:
        sp_ids = [-1]
    total_sp = await _scalar(
        db,
        select(func.count(Staff.id)).where(
            Staff.business_profile_id == user.business_profile_id,
            Staff.manager_id == user.id,
        ),
    )
    active_sp = await _scalar(
        db,
        select(func.count(Staff.id)).where(
            Staff.business_profile_id == user.business_profile_id,
            Staff.manager_id == user.id,
            Staff.is_active.is_(True),
        ),
    )
    return SalesManagerDashboard(
        total_sales_persons=total_sp,
        active_sales_persons=active_sp,
        today_invoices=await _scalar(db, select(func.count(Invoice.id)).where(Invoice.business_profile_id == user.business_profile_id, Invoice.staff_id.in_(sp_ids), Invoice.date == today, Invoice.is_reverse.is_(False))),
        today_revenue=await _revenue(db, (Invoice.business_profile_id == user.business_profile_id) & Invoice.staff_id.in_(sp_ids) & (Invoice.date == today) & (Invoice.is_reverse.is_(False))),
        monthly_invoices=await _scalar(db, select(func.count(Invoice.id)).where(Invoice.business_profile_id == user.business_profile_id, Invoice.staff_id.in_(sp_ids), Invoice.date >= month_start, Invoice.is_reverse.is_(False))),
        monthly_revenue=await _revenue(db, (Invoice.business_profile_id == user.business_profile_id) & Invoice.staff_id.in_(sp_ids) & (Invoice.date >= month_start) & (Invoice.is_reverse.is_(False))),
        returns=await _scalar(db, select(func.count(Return.id)).where(Return.business_profile_id == user.business_profile_id, Return.staff_id.in_(sp_ids))),
        top_performer=None,
    )


@router.get("/dashboard/sales-person", response_model=SalesPersonDashboard)
async def sp_dashboard(db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(require_roles(Role.SALES_PERSON))):
    today = date.today()
    month_start = today.replace(day=1)
    return SalesPersonDashboard(
        today_bills=await _scalar(db, select(func.count(Invoice.id)).where(Invoice.business_profile_id == user.business_profile_id, Invoice.staff_id == user.id, Invoice.date == today, Invoice.is_reverse.is_(False))),
        today_revenue=await _revenue(db, (Invoice.business_profile_id == user.business_profile_id) & (Invoice.staff_id == user.id) & (Invoice.date == today) & (Invoice.is_reverse.is_(False))),
        monthly_bills=await _scalar(db, select(func.count(Invoice.id)).where(Invoice.business_profile_id == user.business_profile_id, Invoice.staff_id == user.id, Invoice.date >= month_start, Invoice.is_reverse.is_(False))),
        monthly_revenue=await _revenue(db, (Invoice.business_profile_id == user.business_profile_id) & (Invoice.staff_id == user.id) & (Invoice.date >= month_start) & (Invoice.is_reverse.is_(False))),
        invoice_count=await InvoiceRepository(db).count_for_staff(user.id),
    )


# ------------------------------ Reports ------------------------------
@router.get("/reports/revenue", response_model=RevenueReport)
async def revenue_report(
    start_date: date | None = Query(default=None, alias="startDate"),
    end_date: date | None = Query(default=None, alias="endDate"),
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(require_roles(Role.BRANCH_MANAGER, Role.SALES_MANAGER)),
):
    start_date, end_date = _resolve_report_range(start_date, end_date)
    if user.role == Role.SALES_MANAGER:
        return RevenueReport(
            scope="sales_manager",
            staff=await _staff_report_rows(
                db,
                business_profile_id=user.business_profile_id,
                role=Role.SALES_PERSON.value,
                start_date=start_date,
                end_date=end_date,
                manager_id=user.id,
            ),
        )

    managers = (
        (
            await db.execute(
                select(Staff)
                .where(
                    Staff.business_profile_id == user.business_profile_id,
                    Staff.role == Role.SALES_MANAGER.value,
                )
                .order_by(Staff.full_name)
            )
        )
        .scalars()
        .all()
    )
    manager_ids = [manager.id for manager in managers]
    staff_rows = await _staff_report_rows(
        db,
        business_profile_id=user.business_profile_id,
        role=Role.SALES_PERSON.value,
        start_date=start_date,
        end_date=end_date,
        manager_ids=manager_ids,
    ) if manager_ids else []

    by_manager = {
        manager.id: ManagerRevenuePerformance(
            manager=StaffReportDTO(
                id=manager.id,
                manager_id=manager.manager_id,
                employee_name=manager.full_name,
                employee_id=manager.employee_code,
                employee_code=manager.employee_code,
                full_name=manager.full_name,
                phone_number=manager.phone,
                phone=manager.phone,
                role=manager.role,
                status="active" if manager.is_active else "inactive",
                active=manager.is_active,
                avatar_initials=_initials(manager.full_name),
                total_bills=0,
                total_invoices=0,
                total_revenue=Decimal("0"),
            ),
            team_revenue=Decimal("0"),
            invoice_count=0,
            sales_persons=[],
        )
        for manager in managers
    }

    for performance in staff_rows:
        manager_id = performance.manager_id
        if manager_id not in by_manager:
            continue
        by_manager[manager_id].sales_persons.append(performance)
        by_manager[manager_id].team_revenue += performance.total_revenue
        by_manager[manager_id].invoice_count += performance.total_invoices

    return RevenueReport(scope="branch_manager", managers=list(by_manager.values()))


@router.get("/reports/payments", response_model=list[PaymentMethodSummary])
async def payments_report(
    start_date: date | None = Query(default=None, alias="startDate"),
    end_date: date | None = Query(default=None, alias="endDate"),
    db: AsyncSession = Depends(get_db),
    user=Depends(require_roles(Role.BRANCH_MANAGER, Role.SALES_MANAGER)),
):
    start_date, end_date = _resolve_report_range(start_date, end_date)
    return await PaymentRepository(db).summary_by_method(user.business_profile_id, start_date, end_date)


@router.get("/reports/returns")
async def returns_report(
    start_date: date | None = Query(default=None, alias="startDate"),
    end_date: date | None = Query(default=None, alias="endDate"),
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(require_roles(Role.BRANCH_MANAGER, Role.SALES_MANAGER)),
):
    start_date, end_date = _resolve_report_range(start_date, end_date)
    stmt = select(Return.staff_id, func.count(Return.id), func.coalesce(func.sum(Return.refund_amount), 0)).where(
        Return.business_profile_id == user.business_profile_id,
        Return.return_date >= start_date,
        Return.return_date <= end_date,
    )
    if user.role == Role.SALES_MANAGER:
        sp_ids = [
            r
            for r in (
                await db.execute(
                    select(Staff.id).where(
                        Staff.business_profile_id == user.business_profile_id,
                        Staff.manager_id == user.id,
                    )
                )
            ).scalars().all()
        ] or [-1]
        stmt = stmt.where(Return.staff_id.in_(sp_ids))
    stmt = stmt.group_by(Return.staff_id)
    rows = (await db.execute(stmt)).all()
    return [{"staff_id": s, "returns": c, "return_value": float(v)} for s, c, v in rows]
