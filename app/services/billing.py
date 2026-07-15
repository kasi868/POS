"""Billing service — cart lifecycle and invoice generation.

The POS cart is modelled as a Draft order. Checkout converts it into an
immutable invoice, records payment, and applies inventory + revenue.
"""
import asyncio
import logging
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.config import settings
from app.core.exceptions import BusinessRuleError, NotFoundError
from app.models.catalog import InventoryLedger
from app.models.sales import Invoice, InvoiceItem, Order, Payment
from app.repositories.repos import (
    CustomerRepository,
    InvoiceRepository,
    OrderItemRepository,
    OrderRepository,
    ProductDiscountRepository,
    ProductQuantityRepository,
    ProductRepository,
)
from app.schemas.transactions import (
    CartLine,
    CartTotals,
    CartView,
    CheckoutRequest,
)
from app.services.common import AuditService, NumberService
from app.utils.helpers import gen_number, line_total, money, split_gst


logger = logging.getLogger("pos_api.inventory")


def is_deadlock_error(exc: BaseException) -> bool:
    original = getattr(exc, "orig", exc)
    return (
        getattr(original, "sqlstate", None) == "40P01"
        or getattr(original, "pgcode", None) == "40P01"
        or "deadlock" in str(original).lower()
    )


class BillingService:
    def __init__(self, db: AsyncSession, user: CurrentUser):
        self.db = db
        self.user = user
        self.orders = OrderRepository(db)
        self.items = OrderItemRepository(db)
        self.products = ProductRepository(db)
        self.discounts = ProductDiscountRepository(db)
        self.invoices = InvoiceRepository(db)
        self.stock = ProductQuantityRepository(db)
        self.customers = CustomerRepository(db)
        self.numbers = NumberService(db)
        self.audit = AuditService(db, user.business_profile_id)

    async def start_cart(self, customer_id: int | None) -> Order:
        customer = await self._get_customer(customer_id) if customer_id else None
        seq = await self.numbers.next_order_seq()
        order = await self.orders.create(
            business_profile_id=self.user.business_profile_id,
            order_number=gen_number("ORD", seq),
            type="sale",
            party_type="customer",
            party_name=self._party_name(customer),
            outlet_id=self.user.outlet_id,
            customer_id=customer_id,
            staff_id=self.user.id,
            status="Draft",
            date=date.today(),
        )
        return order

    async def attach_customer(self, order_id: int, customer_id: int | None) -> None:
        order = await self._get_draft(order_id)
        customer = await self._get_customer(customer_id) if customer_id else None
        order.customer_id = customer.id if customer else None
        order.party_name = self._party_name(customer)
        await self.db.flush()

    async def _get_customer(self, customer_id: int):
        customer = await self.customers.get(customer_id)
        if not customer or customer.outlet_id != self.user.outlet_id:
            raise NotFoundError("Customer not found")
        return customer

    @staticmethod
    def _party_name(customer) -> str:
        if not customer:
            return "Walk-in Customer"
        return customer.name or customer.phone or "Customer"

    async def _discount_pct(self, product_id: int, qty: Decimal) -> Decimal:
        d = await self.discounts.active_for_product(product_id, float(qty), date.today())
        if not d:
            return Decimal("0")
        if d.discount_type == "percentage":
            return Decimal(str(d.discount_value))
        return Decimal("0")  # flat discounts handled at line level elsewhere

    async def scan_add(self, order_id: int, barcode: str, qty: Decimal) -> CartLine:
        order = await self._get_draft(order_id)
        product = await self.products.get_by_barcode(
            barcode,
            business_profile_id=None if settings.POS_GLOBAL_PRODUCT_CATALOG else self.user.business_profile_id,
        )
        if not product or not product.is_active:
            raise NotFoundError(f"No product for barcode {barcode}")
        if await self.products.stock_on_hand(product.id) < qty:
            raise BusinessRuleError("Insufficient stock for this product")
        disc = await self._discount_pct(product.id, qty)
        item = await self.items.create(
            order_id=order.id,
            product_id=product.id,
            quantity=qty,
            rate=product.sell_price,
            gst_rate=product.gst_rate,
        )
        return CartLine(
            order_item_id=item.id,
            product_id=product.id,
            product_name=product.name,
            quantity=qty,
            rate=Decimal(str(product.sell_price)),
            discount_pct=disc,
            gst_rate=Decimal(str(product.gst_rate)),
            line_total=line_total(product.sell_price, qty, disc),
        )

    async def update_line(
        self, order_id: int, item_id: int, product_id: int | None, qty: Decimal | None
    ) -> None:
        await self._get_draft(order_id)
        item = await self.items.get(item_id)
        if not item or item.order_id != order_id:
            raise NotFoundError("Cart line not found")
        if product_id is not None:
            product = await self.products.get(product_id)
            if not product or (
                not settings.POS_GLOBAL_PRODUCT_CATALOG
                and product.business_profile_id != self.user.business_profile_id
            ):
                raise NotFoundError("Product not found")
            item.product_id = product.id
            item.rate = product.sell_price
            item.gst_rate = product.gst_rate
        if qty is not None:
            if qty <= 0:
                raise BusinessRuleError("Quantity must be positive")
            item.quantity = qty
        await self.db.flush()

    async def remove_line(self, order_id: int, item_id: int) -> None:
        await self._get_draft(order_id)
        item = await self.items.get(item_id)
        if not item or item.order_id != order_id:
            raise NotFoundError("Cart line not found")
        await self.items.delete(item)

    async def view(self, order_id: int, inter_state: bool = False) -> CartView:
        order = await self.orders.get_with_items(order_id)
        if not order:
            raise NotFoundError("Cart not found")
        if order.staff_id != self.user.id or order.business_profile_id != self.user.business_profile_id:
            raise BusinessRuleError("Cart belongs to another Sales Person")
        lines: list[CartLine] = []
        for it in order.items:
            disc = await self._discount_pct(it.product_id, Decimal(str(it.quantity)))
            product = await self.products.get(it.product_id)
            if (
                product
                and not settings.POS_GLOBAL_PRODUCT_CATALOG
                and product.business_profile_id != self.user.business_profile_id
            ):
                product = None
            lines.append(
                CartLine(
                    order_item_id=it.id,
                    product_id=it.product_id,
                    product_name=product.name if product else "",
                    quantity=Decimal(str(it.quantity)),
                    rate=Decimal(str(it.rate)),
                    discount_pct=disc,
                    gst_rate=Decimal(str(it.gst_rate)),
                    line_total=line_total(it.rate, it.quantity, disc),
                )
            )
        totals = self._totals(lines, inter_state)
        return CartView(
            order_id=order.id, order_number=order.order_number, lines=lines, totals=totals
        )

    def _totals(self, lines: list[CartLine], inter_state: bool) -> CartTotals:
        subtotal = money(sum((ln.rate * ln.quantity for ln in lines), Decimal("0")))
        taxable = money(sum((ln.line_total for ln in lines), Decimal("0")))
        discount = money(subtotal - taxable)
        cgst = sgst = igst = Decimal("0")
        for ln in lines:
            parts = split_gst(ln.line_total, ln.gst_rate, inter_state)
            cgst += parts["cgst"]
            sgst += parts["sgst"]
            igst += parts["igst"]
        cgst, sgst, igst = money(cgst), money(sgst), money(igst)
        grand = money(taxable + cgst + sgst + igst)
        return CartTotals(
            subtotal=subtotal,
            discount=discount,
            taxable_value=taxable,
            cgst=cgst,
            sgst=sgst,
            igst=igst,
            grand_total=grand,
        )

    async def checkout(self, order_id: int, req: CheckoutRequest) -> Invoice:
        for attempt in range(3):
            try:
                return await self._checkout_once(order_id, req)
            except DBAPIError as exc:
                if not is_deadlock_error(exc) or attempt == 2:
                    logger.exception(
                        "event=pos_checkout_failed order_id=%s attempt=%s deadlock=%s",
                        order_id,
                        attempt + 1,
                        is_deadlock_error(exc),
                    )
                    raise
                await self.db.rollback()
                delay = 0.1 * (2 ** attempt)
                logger.warning(
                    "event=pos_checkout_deadlock_retry order_id=%s attempt=%s delay_seconds=%.3f",
                    order_id,
                    attempt + 1,
                    delay,
                )
                await asyncio.sleep(delay)
        raise BusinessRuleError("Checkout failed after retries")

    async def _checkout_once(self, order_id: int, req: CheckoutRequest) -> Invoice:
        order = await self.orders.get_with_items(order_id, for_update=True)
        if not order:
            raise NotFoundError("Cart not found")
        if order.status != "Draft":
            raise BusinessRuleError("Cart already checked out")
        if order.staff_id != self.user.id or order.business_profile_id != self.user.business_profile_id:
            raise BusinessRuleError("Cart belongs to another Sales Person")
        if order.outlet_id != self.user.outlet_id:
            raise BusinessRuleError("Cart belongs to another outlet")
        if not order.items:
            raise BusinessRuleError("Cannot checkout an empty cart")

        view = await self.view(order_id, req.inter_state)
        t = view.totals
        locked_products = {}
        requested_by_product: dict[int, Decimal] = {}
        for item in order.items:
            requested_by_product[item.product_id] = requested_by_product.get(
                item.product_id,
                Decimal("0"),
            ) + Decimal(str(item.quantity))
        for product_id, requested in sorted(requested_by_product.items()):
            product = await self.products.get_for_update(product_id)
            if not product or (
                not settings.POS_GLOBAL_PRODUCT_CATALOG
                and product.business_profile_id != self.user.business_profile_id
            ):
                raise NotFoundError("Product not found")
            if Decimal(str(product.stock_cached or 0)) < requested:
                raise BusinessRuleError(f"Insufficient stock for {product.name}")
            locked_products[product_id] = product

        for attempt in range(3):
            try:
                seq = await self.numbers.next_invoice_seq()
                async with self.db.begin_nested():
                    invoice = await self.invoices.create(
                        business_profile_id=self.user.business_profile_id,
                        invoice_number=gen_number("INV", seq),
                        order_id=order.id,
                        invoice_type="sale",
                        invoice_direction="outlet_to_customer",
                        outlet_id=self.user.outlet_id,
                        customer_id=order.customer_id,
                        staff_id=self.user.id,
                        is_reverse=False,
                        party_type="customer",
                        party_name=order.party_name,
                        date=date.today(),
                        due_date=date.today() + timedelta(days=0),
                        taxable_value=t.taxable_value,
                        cgst=t.cgst,
                        sgst=t.sgst,
                        igst=t.igst,
                        status="Paid",
                        payment_method=req.payment_method,
                    )
                break
            except IntegrityError:
                if attempt == 2:
                    raise BusinessRuleError(
                        "Could not generate a unique invoice number",
                        code="INVOICE_NUMBER_GENERATION_FAILED",
                    )

        # Record payment
        payment = Payment(
            business_profile_id=self.user.business_profile_id,
            invoice_id=invoice.id,
            outlet_id=self.user.outlet_id,
            staff_id=self.user.id,
            method=req.payment_method,
            amount=t.grand_total,
            direction="in",
        )
        self.db.add(payment)

        # Apply inventory + revenue per line
        for it in order.items:
            product = locked_products.get(it.product_id)
            line = next((ln for ln in view.lines if ln.order_item_id == it.id), None)
            if line:
                tax_parts = split_gst(line.line_total, line.gst_rate, req.inter_state)
                self.db.add(
                    InvoiceItem(
                        invoice_id=invoice.id,
                        order_item_id=it.id,
                        product_id=it.product_id,
                        product_name=product.name if product else f"Product #{it.product_id}",
                        barcode=product.barcode if product else None,
                        sku=product.sku if product else None,
                        category=product.category if product else None,
                        quantity=line.quantity,
                        unit_price=line.rate,
                        discount_pct=line.discount_pct,
                        discount_amount=money((line.rate * line.quantity) - line.line_total),
                        tax_rate=line.gst_rate,
                        tax_amount=money(tax_parts["cgst"] + tax_parts["sgst"] + tax_parts["igst"]),
                        total=money(line.line_total + tax_parts["cgst"] + tax_parts["sgst"] + tax_parts["igst"]),
                        mrp=product.mrp if product else None,
                    )
                )
            if product:
                quantity_sold = Decimal(str(it.quantity))
                idempotency_key = f"POS:CHECKOUT:{order.id}:{it.id}:{product.id}:SALE"
                existing_ledger = await self.db.execute(
                    select(InventoryLedger).where(
                        InventoryLedger.idempotency_key == idempotency_key
                    )
                )
                if existing_ledger.scalar_one_or_none():
                    logger.info(
                        "event=inventory_idempotent_replay product_id=%s idempotency_key=%s source=POS reference_id=%s",
                        product.id,
                        idempotency_key,
                        invoice.id,
                    )
                    continue
                product.qty_sold += quantity_sold
                product.stock_cached = Decimal(str(product.stock_cached or 0)) - quantity_sold
                if Decimal(str(product.stock_cached)) < 0:
                    logger.warning(
                        "event=inventory_negative_blocked product_id=%s change=%s current_stock=%s source=POS reference_id=%s",
                        product.id,
                        -quantity_sold,
                        Decimal(str(product.stock_cached)) + quantity_sold,
                        invoice.id,
                    )
                    raise BusinessRuleError(f"Insufficient stock for {product.name}")
                self.db.add(
                    InventoryLedger(
                        product_id=product.id,
                        business_profile_id=self.user.business_profile_id,
                        outlet_id=self.user.outlet_id,
                        type="SALE",
                        quantity=-quantity_sold,
                        idempotency_key=idempotency_key,
                        user_id=str(self.user.id),
                        source="POS",
                        reference_type="invoice",
                        reference_id=str(invoice.id),
                    )
                )
                logger.info(
                    "event=inventory_update product_id=%s change=%s new_stock=%s source=POS reference_type=invoice reference_id=%s idempotency_key=%s",
                    product.id,
                    -quantity_sold,
                    product.stock_cached,
                    invoice.id,
                    idempotency_key,
                )
                await self.stock.create(
                    product_id=product.id,
                    business_profile_id=self.user.business_profile_id,
                    transaction_type="sale",
                    quantity_change=-quantity_sold,
                    remaining_quantity=product.stock_cached,
                    reference_order_id=order.id,
                    note=f"Sale {invoice.invoice_number}",
                )

        # Update customer stats
        if order.customer_id:
            cust = await self.customers.get(order.customer_id)
            if cust:
                cust.total_spent = Decimal(str(cust.total_spent)) + t.grand_total
                cust.purchase_count += 1
                cust.last_purchase_amount = t.grand_total
                cust.last_purchase_at = date.today()

        order.status = "Completed"
        order.payment_status = "Paid"
        order.inventory_applied = True

        await self.db.flush()
        await self.audit.log(
            "checkout", "invoice", invoice.id,
            {"order": order.order_number, "grand_total": str(t.grand_total)},
        )
        await self.db.refresh(invoice)
        return invoice

    async def _get_draft(self, order_id: int) -> Order:
        order = await self.orders.get(order_id)
        if not order:
            raise NotFoundError("Cart not found")
        if order.status != "Draft":
            raise BusinessRuleError("Cart is no longer editable")
        if order.staff_id != self.user.id:
            raise BusinessRuleError("Cart belongs to another Sales Person")
        if order.business_profile_id != self.user.business_profile_id:
            raise BusinessRuleError("Cart belongs to another business")
        if order.outlet_id != self.user.outlet_id:
            raise BusinessRuleError("Cart belongs to another outlet")
        return order
