"""Import all models so metadata is fully populated."""
from app.models.catalog import (  # noqa: F401
    Category,
    DamagedInventory,
    IdempotencyKey,
    InventoryLedger,
    Product,
    ProductDiscount,
    ProductQuantity,
    Supplier,
)
from app.models.org import (  # noqa: F401
    BusinessProfile,
    Outlet,
    Staff,
)
from app.models.sales import (  # noqa: F401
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

__all__ = [
    "BusinessProfile",
    "Outlet",
    "Staff",
    "Category",
    "Supplier",
    "Product",
    "ProductQuantity",
    "ProductDiscount",
    "InventoryLedger",
    "IdempotencyKey",
    "DamagedInventory",
    "Customer",
    "Order",
    "OrderItem",
    "Invoice",
    "Payment",
    "Return",
    "ReturnItem",
    "Waybill",
    "AuditLog",
]
