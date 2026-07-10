"""Catalog, inventory, and customer endpoints."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_current_user, require_roles
from app.api.pagination import PaginationParams, pagination_params
from app.core.exceptions import ConflictError, NotFoundError
from app.core.roles import Role
from app.db.session import get_db
from app.repositories.repos import (
    CategoryRepository,
    CustomerRepository,
    DamagedInventoryRepository,
    ProductDiscountRepository,
    ProductQuantityRepository,
    ProductRepository,
    SupplierRepository,
)
from app.schemas.common import Message
from app.schemas.masters import (
    CategoryCreate,
    CategoryOut,
    CategoryUpdate,
    CustomerCreate,
    CustomerOut,
    CustomerUpdate,
    DiscountCreate,
    DiscountOut,
    ProductCreate,
    ProductOut,
    ProductQuantityOut,
    ProductUpdate,
    ScanResult,
    StockAdjustment,
    SupplierCreate,
    SupplierOut,
    SupplierUpdate,
)
from app.utils.helpers import line_total

router = APIRouter(tags=["catalog"])

BM = require_roles(Role.BRANCH_MANAGER)
BM_SM = require_roles(Role.BRANCH_MANAGER, Role.SALES_MANAGER)
BM_SM_SP = require_roles(Role.BRANCH_MANAGER, Role.SALES_MANAGER, Role.SALES_PERSON)


# ------------------------------ Categories ------------------------------
@router.get("/categories", response_model=list[CategoryOut])
async def list_categories(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await CategoryRepository(db).list(limit=200)


@router.post("/categories", response_model=CategoryOut, status_code=201)
async def create_category(payload: CategoryCreate, db: AsyncSession = Depends(get_db), user=Depends(BM)):
    repo = CategoryRepository(db)
    if await repo.get_by(name=payload.name):
        raise ConflictError("Category name already exists")
    return await repo.create(**payload.model_dump())


@router.put("/categories/{cat_id}", response_model=CategoryOut)
async def update_category(cat_id: int, payload: CategoryUpdate, db: AsyncSession = Depends(get_db), user=Depends(BM)):
    repo = CategoryRepository(db)
    obj = await repo.get(cat_id)
    if not obj:
        raise NotFoundError("Category not found")
    return await repo.update(obj, **payload.model_dump(exclude_unset=True))


@router.delete("/categories/{cat_id}", response_model=Message)
async def delete_category(cat_id: int, db: AsyncSession = Depends(get_db), user=Depends(BM)):
    repo = CategoryRepository(db)
    obj = await repo.get(cat_id)
    if not obj:
        raise NotFoundError("Category not found")
    await repo.delete(obj)
    return Message(detail="Category deleted")


# ------------------------------ Suppliers ------------------------------
@router.get("/suppliers", response_model=list[SupplierOut])
async def list_suppliers(db: AsyncSession = Depends(get_db), user=Depends(BM)):
    return await SupplierRepository(db).list(limit=200)


@router.post("/suppliers", response_model=SupplierOut, status_code=201)
async def create_supplier(payload: SupplierCreate, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(BM)):
    return await SupplierRepository(db).create(
        business_profile_id=user.business_profile_id, **payload.model_dump()
    )


@router.put("/suppliers/{sid}", response_model=SupplierOut)
async def update_supplier(sid: int, payload: SupplierUpdate, db: AsyncSession = Depends(get_db), user=Depends(BM)):
    repo = SupplierRepository(db)
    obj = await repo.get(sid)
    if not obj:
        raise NotFoundError("Supplier not found")
    return await repo.update(obj, **payload.model_dump(exclude_unset=True))


# ------------------------------ Products ------------------------------
@router.get("/products", response_model=list[ProductOut])
async def list_products(
    q: str | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    return await ProductRepository(db).search(q, pagination.skip, pagination.limit)


@router.get("/products/barcode/{barcode}", response_model=ScanResult)
async def scan_product(
    barcode: str,
    quantity: Decimal = Decimal("1"),
    db: AsyncSession = Depends(get_db),
    user=Depends(require_roles(Role.SALES_PERSON)),
):
    product = await ProductRepository(db).get_by_barcode(barcode)
    if not product:
        raise NotFoundError(f"No product for barcode {barcode}")
    disc = await ProductDiscountRepository(db).active_for_product(
        product.id, float(quantity), date.today()
    )
    disc_pct = Decimal(str(disc.discount_value)) if disc and disc.discount_type == "percentage" else Decimal("0")
    return ScanResult(
        product_id=product.id,
        product_name=product.name,
        quantity=quantity,
        price=Decimal(str(product.sell_price)),
        discount_pct=disc_pct,
        gst_rate=Decimal(str(product.gst_rate)),
        total=line_total(product.sell_price, quantity, disc_pct),
    )


@router.get("/products/{pid}", response_model=ProductOut)
async def get_product(pid: int, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    obj = await ProductRepository(db).get(pid)
    if not obj:
        raise NotFoundError("Product not found")
    return obj


@router.post("/products", response_model=ProductOut, status_code=201)
async def create_product(payload: ProductCreate, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(BM)):
    repo = ProductRepository(db)
    if await repo.get_by_sku(payload.sku):
        raise ConflictError("SKU already exists")
    if payload.barcode and await repo.get_by_barcode(payload.barcode):
        raise ConflictError("Barcode already exists")
    return await repo.create(business_profile_id=user.business_profile_id, **payload.model_dump())


@router.put("/products/{pid}", response_model=ProductOut)
async def update_product(pid: int, payload: ProductUpdate, db: AsyncSession = Depends(get_db), user=Depends(BM)):
    repo = ProductRepository(db)
    obj = await repo.get(pid)
    if not obj:
        raise NotFoundError("Product not found")
    return await repo.update(obj, **payload.model_dump(exclude_unset=True))


@router.post("/products/{pid}/discounts", response_model=DiscountOut, status_code=201)
async def add_discount(pid: int, payload: DiscountCreate, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(BM)):
    if not await ProductRepository(db).get(pid):
        raise NotFoundError("Product not found")
    return await ProductDiscountRepository(db).create(
        product_id=pid, business_profile_id=user.business_profile_id, **payload.model_dump()
    )


@router.get("/products/{pid}/quantities", response_model=list[ProductQuantityOut])
async def stock_history(pid: int, db: AsyncSession = Depends(get_db), user=Depends(BM_SM)):
    return await ProductQuantityRepository(db).history(pid)


@router.post("/products/{pid}/quantities", response_model=ProductQuantityOut, status_code=201)
async def adjust_stock(pid: int, payload: StockAdjustment, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(BM)):
    product = await ProductRepository(db).get(pid)
    if not product:
        raise NotFoundError("Product not found")
    if payload.transaction_type == "purchase" or payload.quantity_change > 0:
        product.qty_bought = Decimal(str(product.qty_bought)) + payload.quantity_change
    return await ProductQuantityRepository(db).create(
        product_id=pid,
        business_profile_id=user.business_profile_id,
        transaction_type=payload.transaction_type,
        quantity_change=payload.quantity_change,
        remaining_quantity=product.stock_on_hand,
        note=payload.note,
    )


# ------------------------------ Inventory ------------------------------
@router.get("/inventory/low-stock", response_model=list[ProductOut])
async def low_stock(db: AsyncSession = Depends(get_db), user=Depends(BM_SM)):
    return await ProductRepository(db).low_stock()


@router.get("/inventory/out-of-stock", response_model=list[ProductOut])
async def out_of_stock(db: AsyncSession = Depends(get_db), user=Depends(BM_SM)):
    return await ProductRepository(db).out_of_stock()


@router.get("/inventory/damaged")
async def damaged_inventory(db: AsyncSession = Depends(get_db), user=Depends(BM_SM)):
    rows = await DamagedInventoryRepository(db).list(limit=200)
    return [
        {
            "id": r.id,
            "product_id": r.product_id,
            "quantity": r.quantity,
            "damage_type": r.damage_type,
            "disposition": r.disposition,
            "return_id": r.return_id,
        }
        for r in rows
    ]


# ------------------------------ Customers ------------------------------
@router.get("/customers", response_model=list[CustomerOut])
async def list_customers(db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    return await CustomerRepository(db).list(limit=200, outlet_id=user.outlet_id)


@router.get("/customers/phone/{phone}", response_model=CustomerOut)
async def customer_by_phone(phone: str, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    obj = await CustomerRepository(db).get_by_phone(user.outlet_id, phone)
    if not obj:
        raise NotFoundError("Customer not found")
    return obj


@router.post("/customers", response_model=CustomerOut, status_code=201)
async def create_customer(
    payload: CustomerCreate,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(BM_SM_SP),
):
    repo = CustomerRepository(db)
    if payload.phone and await repo.get_by_phone(user.outlet_id, payload.phone):
        raise ConflictError("Customer with this phone already exists")
    return await repo.create(outlet_id=user.outlet_id, **payload.model_dump())


@router.put("/customers/{cid}", response_model=CustomerOut)
async def update_customer(
    cid: int,
    payload: CustomerUpdate,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(BM_SM_SP),
):
    repo = CustomerRepository(db)
    obj = await repo.get(cid)
    if not obj:
        raise NotFoundError("Customer not found")
    return await repo.update(obj, **payload.model_dump(exclude_unset=True))
