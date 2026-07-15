"""Request/response schemas for the transactional flow."""
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field, computed_field

from app.schemas.common import ORMModel


# --------------------------- Cart / Billing ---------------------------
class CartStart(BaseModel):
    customer_phone: Optional[str] = None
    customer_id: Optional[int] = None


class CartScan(BaseModel):
    barcode: str = Field(min_length=1, max_length=80)
    quantity: Decimal = Field(default=Decimal("1"), gt=0)


class CartLineUpdate(BaseModel):
    product_id: Optional[int] = None
    quantity: Optional[Decimal] = Field(default=None, gt=0)


class CartCustomerUpdate(BaseModel):
    customer_id: Optional[int] = None


class CartLine(BaseModel):
    order_item_id: int
    product_id: int
    product_name: str
    quantity: Decimal
    rate: Decimal
    discount_pct: Decimal
    gst_rate: Decimal
    line_total: Decimal


class CartTotals(BaseModel):
    subtotal: Decimal
    discount: Decimal
    taxable_value: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    grand_total: Decimal


class CartView(BaseModel):
    order_id: int
    order_number: str
    lines: List[CartLine]
    totals: CartTotals


class CheckoutRequest(BaseModel):
    payment_method: str = Field(
        min_length=1,
        max_length=30,
        examples=["cash", "upi", "card", "wallet"],
    )
    inter_state: bool = False


# ----------------------------- Invoice -----------------------------
class InvoiceItemOut(ORMModel):
    id: int
    invoice_id: int
    order_item_id: Optional[int]
    product_id: int
    product_name: str
    barcode: Optional[str]
    sku: Optional[str]
    category: Optional[str]
    quantity: Decimal
    unit_price: Decimal
    discount_pct: Decimal
    discount_amount: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    total: Decimal
    mrp: Optional[Decimal]


class InvoiceOut(ORMModel):
    id: int
    invoice_number: str
    order_id: Optional[int]
    invoice_type: str
    is_reverse: bool
    linked_invoice_id: Optional[int]
    outlet_id: Optional[int]
    customer_id: Optional[int]
    staff_id: Optional[int]
    party_name: str
    date: date
    due_date: date
    taxable_value: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    status: str
    payment_method: Optional[str]
    created_at: datetime
    items: List[InvoiceItemOut] = []

    @computed_field
    @property
    def lines(self) -> List[InvoiceItemOut]:
        return self.items


# ----------------------------- Payment -----------------------------
class PaymentCreate(BaseModel):
    invoice_id: int
    method: str
    amount: Decimal
    direction: str = "in"
    reference_no: Optional[str] = None


class PaymentOut(ORMModel):
    id: int
    invoice_id: int
    method: str
    amount: Decimal
    direction: str
    reference_no: Optional[str]
    created_at: datetime


class PaymentMethodSummary(BaseModel):
    method: str
    total: Decimal


class StaffReportDTO(BaseModel):
    id: int
    manager_id: Optional[int] = None
    employee_name: str
    employee_id: str
    employee_code: str
    full_name: str
    phone_number: Optional[str]
    phone: Optional[str]
    role: str
    status: str
    active: bool
    avatar_initials: str
    total_bills: int
    total_invoices: int
    total_revenue: Decimal


class ManagerRevenuePerformance(BaseModel):
    manager: StaffReportDTO
    team_revenue: Decimal
    invoice_count: int
    sales_persons: List[StaffReportDTO]


class RevenueReport(BaseModel):
    scope: str
    staff: List[StaffReportDTO] = []
    managers: List[ManagerRevenuePerformance] = []


# ----------------------------- Returns -----------------------------
class ReturnLookup(BaseModel):
    invoice_number: Optional[str] = None
    barcode: Optional[str] = None
    customer_phone: Optional[str] = None


class ReturnItemIn(BaseModel):
    invoice_item_id: Optional[int] = None
    product_id: Optional[int] = None
    order_item_id: Optional[int] = None
    quantity: Decimal = Field(gt=0)
    damage_type: Optional[str] = None
    remarks: Optional[str] = None


class ReturnCreate(BaseModel):
    original_invoice_id: int
    reason: Optional[str] = None
    resolution: str = "refund"
    refund_method: Optional[str] = None
    remarks: Optional[str] = None
    items: List[ReturnItemIn] = Field(min_length=1)


class ReturnItemOut(ORMModel):
    id: int
    product_id: int
    quantity: Decimal
    rate: Decimal
    discount: Decimal
    gst_rate: Decimal
    line_refund: Decimal
    damage_type: Optional[str]
    remarks: Optional[str]


class ReturnOut(ORMModel):
    id: int
    return_number: str
    original_invoice_id: int
    reversal_invoice_id: Optional[int]
    outlet_id: Optional[int]
    customer_id: Optional[int]
    staff_id: Optional[int]
    return_date: date
    reason: Optional[str]
    resolution: str
    refund_method: Optional[str]
    refund_amount: Decimal
    status: str
    items: List[ReturnItemOut] = []
    created_at: datetime


class ReturnStatusUpdate(BaseModel):
    status: str = Field(min_length=1, max_length=40)


# ---------------------------- Dashboards ----------------------------
class BranchManagerDashboard(BaseModel):
    sales_managers: int
    sales_persons: int
    products: int
    customers: int
    today_sales: Decimal
    today_revenue: Decimal
    low_stock: int
    pending_orders: int


class SalesManagerDashboard(BaseModel):
    total_sales_persons: int
    active_sales_persons: int
    today_invoices: int
    today_revenue: Decimal
    monthly_invoices: int
    monthly_revenue: Decimal
    returns: int
    top_performer: Optional[str]


class SalesPersonDashboard(BaseModel):
    today_bills: int
    today_revenue: Decimal
    monthly_bills: int
    monthly_revenue: Decimal
    invoice_count: int
