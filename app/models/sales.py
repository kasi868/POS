"""ORM models — sales, invoicing, returns."""
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base, TimestampMixin


class Customer(Base, TimestampMixin):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    outlet_id: Mapped[int] = mapped_column(
        ForeignKey("outlets.id", ondelete="CASCADE"), nullable=False
    )
    phone: Mapped[Optional[str]] = mapped_column(String(30), index=True)
    name: Mapped[Optional[str]] = mapped_column(String(180))
    email: Mapped[Optional[str]] = mapped_column(String(150))
    address: Mapped[Optional[str]] = mapped_column(Text)
    city: Mapped[Optional[str]] = mapped_column(String(80))
    state: Mapped[Optional[str]] = mapped_column(String(80))
    pincode: Mapped[Optional[str]] = mapped_column(String(20))
    total_spent: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    purchase_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    loyalty_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_purchase_amount: Mapped[float] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    last_purchase_at: Mapped[Optional[date]] = mapped_column(Date)
    notes: Mapped[Optional[str]] = mapped_column(Text)


class Order(Base, TimestampMixin):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_profile_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("business_profiles.id")
    )
    order_number: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    party_type: Mapped[str] = mapped_column(String(20), nullable=False)
    party_name: Mapped[str] = mapped_column(String(180), nullable=False)
    outlet_id: Mapped[Optional[int]] = mapped_column(ForeignKey("outlets.id"))
    customer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("customers.id"))
    supplier_id: Mapped[Optional[int]] = mapped_column(ForeignKey("suppliers.id"))
    staff_id: Mapped[Optional[int]] = mapped_column(ForeignKey("staff.id"), index=True)
    status: Mapped[str] = mapped_column(String(60), nullable=False, default="Draft")
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    payment_status: Mapped[str] = mapped_column(String(60), nullable=False, default="Unpaid")
    inventory_applied: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", lazy="selectin"
    )


class OrderItem(Base, TimestampMixin):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    quantity: Mapped[float] = mapped_column(Numeric(12, 3), nullable=False)
    unit_type: Mapped[str] = mapped_column(String(40), nullable=False, default="pieces")
    unit_label: Mapped[str] = mapped_column(String(60), nullable=False, default="Pieces")
    package_count: Mapped[Optional[float]] = mapped_column(Numeric(12, 3))
    package_size: Mapped[Optional[float]] = mapped_column(Numeric(12, 3))
    package_size_unit: Mapped[Optional[str]] = mapped_column(String(40))
    rate: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    gst_rate: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False)

    order: Mapped["Order"] = relationship(back_populates="items")


class Invoice(Base, TimestampMixin):
    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_profile_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("business_profiles.id")
    )
    invoice_number: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("orders.id"))
    invoice_type: Mapped[str] = mapped_column(String(30), nullable=False)
    invoice_direction: Mapped[str] = mapped_column(
        String(40), nullable=False, default="outlet_to_customer"
    )
    linked_invoice_id: Mapped[Optional[int]] = mapped_column(ForeignKey("invoices.id"))
    outlet_id: Mapped[Optional[int]] = mapped_column(ForeignKey("outlets.id"))
    customer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("customers.id"))
    staff_id: Mapped[Optional[int]] = mapped_column(ForeignKey("staff.id"), index=True)
    is_reverse: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    party_type: Mapped[str] = mapped_column(String(20), nullable=False)
    party_name: Mapped[str] = mapped_column(String(180), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    taxable_value: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    cgst: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    sgst: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    igst: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(60), nullable=False, default="Unpaid")
    payment_method: Mapped[Optional[str]] = mapped_column(String(30))

    items: Mapped[list["InvoiceItem"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", lazy="selectin"
    )

    @property
    def grand_total(self) -> float:
        return (
            float(self.taxable_value)
            + float(self.cgst)
            + float(self.sgst)
            + float(self.igst)
        )


class InvoiceItem(Base, TimestampMixin):
    __tablename__ = "invoice_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    order_item_id: Mapped[Optional[int]] = mapped_column(ForeignKey("order_items.id"))
    product_id: Mapped[int] = mapped_column(Integer, nullable=False)
    product_name: Mapped[str] = mapped_column(String(180), nullable=False)
    barcode: Mapped[Optional[str]] = mapped_column(String(80))
    sku: Mapped[Optional[str]] = mapped_column(String(80))
    category: Mapped[Optional[str]] = mapped_column(String(100))
    quantity: Mapped[float] = mapped_column(Numeric(12, 3), nullable=False)
    unit_price: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    discount_pct: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    discount_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    tax_rate: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    tax_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    total: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    mrp: Mapped[Optional[float]] = mapped_column(Numeric(12, 2))

    invoice: Mapped["Invoice"] = relationship(back_populates="items")


class Payment(Base, TimestampMixin):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_profile_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("business_profiles.id")
    )
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False
    )
    outlet_id: Mapped[Optional[int]] = mapped_column(ForeignKey("outlets.id"))
    staff_id: Mapped[Optional[int]] = mapped_column(ForeignKey("staff.id"), index=True)
    method: Mapped[str] = mapped_column(String(30), nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    direction: Mapped[str] = mapped_column(String(10), nullable=False, default="in")
    reference_no: Mapped[Optional[str]] = mapped_column(String(120))


class Return(Base, TimestampMixin):
    __tablename__ = "returns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_profile_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("business_profiles.id")
    )
    return_number: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    original_invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id"), nullable=False
    )
    reversal_invoice_id: Mapped[Optional[int]] = mapped_column(ForeignKey("invoices.id"))
    outlet_id: Mapped[Optional[int]] = mapped_column(ForeignKey("outlets.id"))
    customer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("customers.id"))
    staff_id: Mapped[Optional[int]] = mapped_column(ForeignKey("staff.id"))
    return_date: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text)
    resolution: Mapped[str] = mapped_column(String(20), nullable=False, default="refund")
    refund_method: Mapped[Optional[str]] = mapped_column(String(30))
    refund_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    status: Mapped[str] = mapped_column(
        String(40), nullable=False, default="submitted", index=True
    )
    remarks: Mapped[Optional[str]] = mapped_column(Text)

    items: Mapped[list["ReturnItem"]] = relationship(
        back_populates="return_", cascade="all, delete-orphan", lazy="selectin"
    )


class ReturnItem(Base, TimestampMixin):
    __tablename__ = "return_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    return_id: Mapped[int] = mapped_column(
        ForeignKey("returns.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    order_item_id: Mapped[Optional[int]] = mapped_column(ForeignKey("order_items.id"))
    quantity: Mapped[float] = mapped_column(Numeric(12, 3), nullable=False)
    rate: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    discount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    gst_rate: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    line_refund: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    damage_type: Mapped[Optional[str]] = mapped_column(String(40))
    remarks: Mapped[Optional[str]] = mapped_column(Text)

    return_: Mapped["Return"] = relationship(back_populates="items")


class Waybill(Base, TimestampMixin):
    __tablename__ = "waybills"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    waybill_number: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    generated_at: Mapped[date] = mapped_column(Date, nullable=False)
    valid_until: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="Active")
    transport_mode: Mapped[str] = mapped_column(
        String(40), nullable=False, default="Unspecified"
    )
    vehicle_number: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    from_name: Mapped[str] = mapped_column(String(180), nullable=False, default="")
    to_name: Mapped[str] = mapped_column(String(180), nullable=False, default="")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_profile_id: Mapped[Optional[int]] = mapped_column(ForeignKey("business_profiles.id"), index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(80), nullable=False)
    details: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class DocumentSequence(Base, TimestampMixin):
    __tablename__ = "document_sequences"

    family: Mapped[str] = mapped_column(String(30), primary_key=True)
    next_value: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
