"""POS billing, invoice, and payment endpoints."""
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_current_user, require_roles
from app.api.pagination import PaginationParams, pagination_params
from app.core.exceptions import NotFoundError
from app.core.roles import Role
from app.db.session import get_db
from app.repositories.repos import (
    InvoiceRepository,
    PaymentRepository,
)
from app.schemas.transactions import (
    CartCustomerUpdate,
    CartLine,
    CartScan,
    CartStart,
    CartView,
    CheckoutRequest,
    InvoiceOut,
    PaymentMethodSummary,
    PaymentOut,
)
from app.services.billing import BillingService
from app.services.idempotency import begin_idempotent_request, complete_idempotent_request

router = APIRouter(tags=["billing"])
SP = require_roles(Role.SALES_PERSON)
BM_SM = require_roles(Role.BRANCH_MANAGER, Role.SALES_MANAGER)


def _can_see_invoice(invoice, user: CurrentUser) -> bool:
    if invoice.business_profile_id != user.business_profile_id:
        return False
    if user.role == Role.SALES_PERSON:
        return invoice.staff_id == user.id and invoice.outlet_id == user.outlet_id
    return True


# ------------------------------ POS Cart ------------------------------
@router.post("/pos/cart", status_code=201)
async def start_cart(payload: CartStart, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(SP)):
    svc = BillingService(db, user)
    order = await svc.start_cart(payload.customer_id)
    return {"order_id": order.id, "order_number": order.order_number}


@router.patch("/pos/cart/{order_id}/customer")
async def attach_customer(
    order_id: int,
    payload: CartCustomerUpdate,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(SP),
):
    await BillingService(db, user).attach_customer(order_id, payload.customer_id)
    return {"detail": "Customer updated"}


@router.post("/pos/cart/{order_id}/scan", response_model=CartLine)
async def scan(order_id: int, payload: CartScan, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(SP)):
    return await BillingService(db, user).scan_add(order_id, payload.barcode, payload.quantity)


@router.patch("/pos/cart/{order_id}/items/{item_id}")
async def update_line(
    order_id: int,
    item_id: int,
    product_id: int | None = None,
    quantity: Decimal | None = None,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(SP),
):
    await BillingService(db, user).update_line(order_id, item_id, product_id, quantity)
    return {"detail": "Line updated"}


@router.delete("/pos/cart/{order_id}/items/{item_id}")
async def remove_line(order_id: int, item_id: int, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(SP)):
    await BillingService(db, user).remove_line(order_id, item_id)
    return {"detail": "Line removed"}


@router.get("/pos/cart/{order_id}/totals", response_model=CartView)
async def cart_totals(order_id: int, inter_state: bool = False, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(SP)):
    return await BillingService(db, user).view(order_id, inter_state)


@router.post("/pos/cart/{order_id}/checkout", response_model=InvoiceOut)
async def checkout(
    order_id: int,
    payload: CheckoutRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(SP),
):
    idem = await begin_idempotent_request(
        db,
        idempotency_key,
        f"POS:POST:/pos/cart/{order_id}/checkout",
        {"order_id": order_id, **payload.model_dump()},
    )
    if idem.replay_body is not None:
        return idem.replay_body
    invoice = await BillingService(db, user).checkout(order_id, payload)
    response = InvoiceOut.model_validate(invoice).model_dump(mode="json")
    complete_idempotent_request(idem, response, status.HTTP_201_CREATED)
    return response


# ------------------------------ Invoices ------------------------------
@router.get("/invoices", response_model=list[InvoiceOut])
async def list_invoices(
    pagination: PaginationParams = Depends(pagination_params),
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_user),
):
    repo = InvoiceRepository(db)
    if user.role == Role.SALES_PERSON:
        return await repo.list_for_staff(user.id, pagination.skip, pagination.limit, cursor=pagination.cursor)
    return await repo.list_for_business(
        user.business_profile_id,
        pagination.skip,
        pagination.limit,
        cursor=pagination.cursor,
    )


@router.get("/invoices/number/{invoice_number}", response_model=InvoiceOut)
async def invoice_by_number(invoice_number: str, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    obj = await InvoiceRepository(db).get_by_number(invoice_number)
    if not obj or not _can_see_invoice(obj, user):
        raise NotFoundError("Invoice not found")
    return obj


@router.get("/invoices/{iid}", response_model=InvoiceOut)
async def get_invoice(iid: int, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    obj = await InvoiceRepository(db).get_with_items(iid)
    if not obj or not _can_see_invoice(obj, user):
        raise NotFoundError("Invoice not found")
    return obj


@router.get("/invoices/{iid}/payments", response_model=list[PaymentOut])
async def invoice_payments(iid: int, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(BM_SM)):
    obj = await InvoiceRepository(db).get_visible(iid, user.business_profile_id)
    if not obj:
        raise NotFoundError("Invoice not found")
    return await PaymentRepository(db).list(limit=100, invoice_id=iid)


# ------------------------------ Payments ------------------------------
@router.get("/payments/summary", response_model=list[PaymentMethodSummary])
async def payments_summary(db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(BM_SM)):
    return await PaymentRepository(db).summary_by_method(user.business_profile_id)
