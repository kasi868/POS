"""Entity-specific repositories with custom query methods."""
from datetime import date
from typing import Optional, Sequence

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import (
    Category,
    DamagedInventory,
    Product,
    ProductDiscount,
    ProductQuantity,
    Supplier,
)
from app.models.org import BusinessProfile, Outlet, Staff
from app.models.sales import (
    AuditLog,
    Customer,
    Invoice,
    Order,
    OrderItem,
    Payment,
    Return,
    ReturnItem,
    Waybill,
)
from app.repositories.base import BaseRepository


class StaffRepository(BaseRepository[Staff]):
    def __init__(self, db: AsyncSession):
        super().__init__(Staff, db)

    async def get_by_code(self, employee_code: str) -> Optional[Staff]:
        return await self.get_by(employee_code=employee_code)

    async def list_subordinates(self, manager_id: int) -> Sequence[Staff]:
        stmt = select(Staff).where(Staff.manager_id == manager_id).order_by(Staff.full_name)
        return (await self.db.execute(stmt)).scalars().all()

    async def list_by_role(
        self, business_profile_id: int, role: str
    ) -> Sequence[Staff]:
        stmt = select(Staff).where(
            and_(
                Staff.business_profile_id == business_profile_id,
                Staff.role == role,
            )
        )
        return (await self.db.execute(stmt)).scalars().all()


class BusinessProfileRepository(BaseRepository[BusinessProfile]):
    def __init__(self, db: AsyncSession):
        super().__init__(BusinessProfile, db)


class OutletRepository(BaseRepository[Outlet]):
    def __init__(self, db: AsyncSession):
        super().__init__(Outlet, db)


class CategoryRepository(BaseRepository[Category]):
    def __init__(self, db: AsyncSession):
        super().__init__(Category, db)


class SupplierRepository(BaseRepository[Supplier]):
    def __init__(self, db: AsyncSession):
        super().__init__(Supplier, db)


class ProductRepository(BaseRepository[Product]):
    def __init__(self, db: AsyncSession):
        super().__init__(Product, db)

    async def get_by_barcode(self, barcode: str) -> Optional[Product]:
        return await self.get_by(barcode=barcode)

    async def get_by_sku(self, sku: str) -> Optional[Product]:
        return await self.get_by(sku=sku)

    async def search(
        self, q: Optional[str], skip: int, limit: int
    ) -> Sequence[Product]:
        stmt = select(Product)
        if q:
            like = f"%{q}%"
            stmt = stmt.where(
                Product.name.ilike(like) | Product.sku.ilike(like)
            )
        stmt = stmt.order_by(Product.name).offset(skip).limit(limit)
        return (await self.db.execute(stmt)).scalars().all()

    async def low_stock(self) -> Sequence[Product]:
        stmt = select(Product).where(
            (Product.qty_bought - Product.qty_sold - Product.damaged_qty)
            <= Product.reorder_level
        )
        return (await self.db.execute(stmt)).scalars().all()

    async def out_of_stock(self) -> Sequence[Product]:
        stmt = select(Product).where(
            (Product.qty_bought - Product.qty_sold - Product.damaged_qty) <= 0
        )
        return (await self.db.execute(stmt)).scalars().all()


class ProductQuantityRepository(BaseRepository[ProductQuantity]):
    def __init__(self, db: AsyncSession):
        super().__init__(ProductQuantity, db)

    async def history(self, product_id: int) -> Sequence[ProductQuantity]:
        stmt = (
            select(ProductQuantity)
            .where(ProductQuantity.product_id == product_id)
            .order_by(ProductQuantity.id.desc())
        )
        return (await self.db.execute(stmt)).scalars().all()


class ProductDiscountRepository(BaseRepository[ProductDiscount]):
    def __init__(self, db: AsyncSession):
        super().__init__(ProductDiscount, db)

    async def active_for_product(
        self, product_id: int, qty: float, on: date
    ) -> Optional[ProductDiscount]:
        stmt = (
            select(ProductDiscount)
            .where(
                ProductDiscount.product_id == product_id,
                ProductDiscount.is_active.is_(True),
                ProductDiscount.min_quantity <= qty,
            )
            .order_by(ProductDiscount.discount_value.desc())
        )
        for d in (await self.db.execute(stmt)).scalars().all():
            if (d.start_date is None or d.start_date <= on) and (
                d.end_date is None or d.end_date >= on
            ):
                return d
        return None


class DamagedInventoryRepository(BaseRepository[DamagedInventory]):
    def __init__(self, db: AsyncSession):
        super().__init__(DamagedInventory, db)


class CustomerRepository(BaseRepository[Customer]):
    def __init__(self, db: AsyncSession):
        super().__init__(Customer, db)

    async def get_by_phone(self, outlet_id: int, phone: str) -> Optional[Customer]:
        return await self.get_by(outlet_id=outlet_id, phone=phone)


class OrderRepository(BaseRepository[Order]):
    def __init__(self, db: AsyncSession):
        super().__init__(Order, db)

    async def get_with_items(self, order_id: int) -> Optional[Order]:
        stmt = select(Order).where(Order.id == order_id)
        return (await self.db.execute(stmt)).scalar_one_or_none()


class OrderItemRepository(BaseRepository[OrderItem]):
    def __init__(self, db: AsyncSession):
        super().__init__(OrderItem, db)

    async def list_for_order(self, order_id: int) -> Sequence[OrderItem]:
        stmt = select(OrderItem).where(OrderItem.order_id == order_id)
        return (await self.db.execute(stmt)).scalars().all()


class InvoiceRepository(BaseRepository[Invoice]):
    def __init__(self, db: AsyncSession):
        super().__init__(Invoice, db)

    async def get_by_number(self, invoice_number: str) -> Optional[Invoice]:
        return await self.get_by(invoice_number=invoice_number)

    async def latest_sale_containing_product(
        self,
        product_id: int,
        outlet_id: int | None,
    ) -> Optional[Invoice]:
        stmt = (
            select(Invoice)
            .join(Order, Order.id == Invoice.order_id)
            .join(OrderItem, OrderItem.order_id == Order.id)
            .where(
                Invoice.is_reverse.is_(False),
                OrderItem.product_id == product_id,
            )
            .order_by(Invoice.id.desc())
            .limit(1)
        )
        if outlet_id is not None:
            stmt = stmt.where(Invoice.outlet_id == outlet_id)
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def list_for_staff(
        self, staff_id: int, skip: int, limit: int
    ) -> Sequence[Invoice]:
        stmt = (
            select(Invoice)
            .where(Invoice.staff_id == staff_id, Invoice.is_reverse.is_(False))
            .order_by(Invoice.id.desc())
            .offset(skip)
            .limit(limit)
        )
        return (await self.db.execute(stmt)).scalars().all()

    async def revenue_by_staff(self, staff_id: int) -> float:
        stmt = select(
            func.coalesce(
                func.sum(
                    Invoice.taxable_value + Invoice.cgst + Invoice.sgst + Invoice.igst
                ),
                0,
            )
        ).where(Invoice.staff_id == staff_id, Invoice.is_reverse.is_(False))
        return float((await self.db.execute(stmt)).scalar_one())

    async def count_for_staff(self, staff_id: int) -> int:
        return await self.count(staff_id=staff_id, is_reverse=False)


class PaymentRepository(BaseRepository[Payment]):
    def __init__(self, db: AsyncSession):
        super().__init__(Payment, db)

    async def summary_by_method(self) -> list[dict]:
        stmt = (
            select(Payment.method, func.sum(Payment.amount))
            .where(Payment.direction == "in")
            .group_by(Payment.method)
        )
        rows = (await self.db.execute(stmt)).all()
        return [{"method": m, "total": float(t)} for m, t in rows]


class ReturnRepository(BaseRepository[Return]):
    def __init__(self, db: AsyncSession):
        super().__init__(Return, db)

    async def get_by_number(self, return_number: str) -> Optional[Return]:
        return await self.get_by(return_number=return_number)


class ReturnItemRepository(BaseRepository[ReturnItem]):
    def __init__(self, db: AsyncSession):
        super().__init__(ReturnItem, db)


class WaybillRepository(BaseRepository[Waybill]):
    def __init__(self, db: AsyncSession):
        super().__init__(Waybill, db)


class AuditLogRepository(BaseRepository[AuditLog]):
    def __init__(self, db: AsyncSession):
        super().__init__(AuditLog, db)
