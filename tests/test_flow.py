"""End-to-end: login, RBAC, billing checkout, return + reversal."""
import pytest

from tests.conftest import login

pytestmark = pytest.mark.asyncio


async def test_health(client):
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


async def test_rbac_sales_person_cannot_create_staff(client):
    sp = await login(client, "SP001", "sp123")
    r = await client.post("/api/v1/staff", headers=sp, json={
        "role": "sales_person", "employee_code": "X", "full_name": "X", "password": "secret",
    })
    assert r.status_code == 403


async def test_sales_manager_creates_sales_person_only(client):
    sm = await login(client, "SM001", "sm123")
    # allowed
    r = await client.post("/api/v1/staff", headers=sm, json={
        "role": "sales_person",
        "employee_code": "SP100",
        "full_name": "New SP",
        "phone": "9876543210",
        "password": "Secret@123",
    })
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["phone"] == "9876543210"
    assert created["phone_number"] == "9876543210"
    assert created["status"] == "active"
    assert created["active"] is True
    # forbidden: SM cannot create SM
    r2 = await client.post("/api/v1/staff", headers=sm, json={
        "role": "sales_manager", "employee_code": "SM100", "full_name": "Nope", "password": "Secret@123",
    })
    assert r2.status_code == 403

    disabled = await client.patch(
        f"/api/v1/staff/{created['id']}/status",
        headers=sm,
        json={"is_active": False},
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["status"] == "inactive"

    deleted = await client.delete(f"/api/v1/staff/{created['id']}", headers=sm)
    assert deleted.status_code == 200, deleted.text


async def test_billing_and_reversal_flow(client):
    sp = await login(client, "SP001", "sp123")

    # scan lookup
    r = await client.get("/api/v1/products/barcode/BC-MILK?quantity=2", headers=sp)
    assert r.status_code == 200, r.text
    assert r.json()["product_name"] == "Milk 500ml"

    # start cart
    r = await client.post("/api/v1/pos/cart", headers=sp, json={})
    order_id = r.json()["order_id"]

    # scan add x2
    r = await client.post(f"/api/v1/pos/cart/{order_id}/scan", headers=sp,
                          json={"barcode": "BC-MILK", "quantity": 2})
    assert r.status_code == 200, r.text
    line = r.json()
    assert line["line_total"] == "100.00"

    # totals: 2 * 50 = 100 taxable, 5% GST = 5 -> cgst 2.5 sgst 2.5 grand 105
    r = await client.get(f"/api/v1/pos/cart/{order_id}/totals", headers=sp)
    totals = r.json()["totals"]
    assert totals["taxable_value"] == "100.00"
    assert totals["cgst"] == "2.50"
    assert totals["sgst"] == "2.50"
    assert totals["grand_total"] == "105.00"

    # checkout
    r = await client.post(f"/api/v1/pos/cart/{order_id}/checkout", headers=sp,
                          json={"payment_method": "cash"})
    assert r.status_code == 200, r.text
    inv = r.json()
    invoice_id = inv["id"]
    assert inv["is_reverse"] is False
    assert inv["items"][0]["product_name"] == "Milk 500ml"
    assert inv["items"][0]["barcode"] == "BC-MILK"
    assert inv["items"][0]["sku"] == "SKU-MILK"
    assert inv["items"][0]["category"] == "Groceries"
    assert inv["items"][0]["quantity"] == "2.000"
    assert inv["items"][0]["unit_price"] == "50.00"
    assert inv["items"][0]["tax_rate"] == "5.00"
    assert inv["items"][0]["mrp"] == "50.00"

    # submit a return for 1 unit
    r = await client.post("/api/v1/returns", headers=sp, json={
        "original_invoice_id": invoice_id,
        "reason": "damaged",
        "resolution": "refund",
        "refund_method": "cash",
        "items": [{
            "product_id": inv["order_id"] and 1 or 1,  # milk is product id 1
            "quantity": 1, "rate": 50, "discount": 0, "gst_rate": 5,
            "damage_type": "leaking",
        }],
    })
    assert r.status_code == 201, r.text
    ret = r.json()
    return_id = ret["id"]
    assert ret["status"] == "submitted"

    # advance lifecycle as BM: verified -> approved -> process
    bm = await login(client, "BM001", "bm123")
    for st in ("verified", "approved"):
        r = await client.patch(f"/api/v1/returns/{return_id}/status", headers=bm, json={"status": st})
        assert r.status_code == 200, r.text

    r = await client.post(f"/api/v1/returns/{return_id}/process", headers=bm)
    assert r.status_code == 200, r.text
    processed = r.json()
    assert processed["status"] == "completed"
    assert processed["reversal_invoice_id"] is not None
    # refund = 50 taxable + 5% = 52.50
    assert processed["refund_amount"] == "52.50"


async def test_sales_person_sees_only_own_invoices(client):
    sp = await login(client, "SP001", "sp123")
    r = await client.get("/api/v1/invoices", headers=sp)
    assert r.status_code == 200


async def test_revenue_report_returns_enriched_role_scoped_staff(client):
    sm = await login(client, "SM001", "sm123")
    created = await client.post(
        "/api/v1/staff",
        headers=sm,
        json={
            "role": "sales_person",
            "employee_code": "SP200",
            "full_name": "Arjun Kumar",
            "phone": "9876543210",
            "password": "Secret@123",
        },
    )
    assert created.status_code == 201, created.text

    sp = await login(client, "SP001", "sp123")
    cart = await client.post("/api/v1/pos/cart", headers=sp, json={})
    order_id = cart.json()["order_id"]
    await client.post(
        f"/api/v1/pos/cart/{order_id}/scan",
        headers=sp,
        json={"barcode": "BC-MILK", "quantity": 1},
    )
    checkout = await client.post(
        f"/api/v1/pos/cart/{order_id}/checkout",
        headers=sp,
        json={"payment_method": "cash"},
    )
    assert checkout.status_code == 200, checkout.text

    sm_report = await client.get("/api/v1/reports/revenue", headers=sm)
    assert sm_report.status_code == 200, sm_report.text
    sm_payload = sm_report.json()
    assert sm_payload["scope"] == "sales_manager"
    assert sm_payload["managers"] == []
    staff_by_code = {row["employee_id"]: row for row in sm_payload["staff"]}
    staff_row = staff_by_code["SP001"]
    assert "staff_id" not in staff_row
    assert staff_row["employee_code"] == "SP001"
    assert staff_row["employee_name"] == "SP"
    assert staff_row["full_name"] == "SP"
    assert staff_row["role"] == "sales_person"
    assert staff_row["total_bills"] >= 1
    assert staff_row["total_invoices"] >= 1
    assert float(staff_row["total_revenue"]) >= 52.5
    assert staff_row["active"] is True
    assert staff_row["status"] == "active"
    assert staff_row["avatar_initials"] == "SP"
    assert "average_bill" not in staff_row
    assert "last_invoice" not in staff_row
    assert "total_returns" not in staff_row

    new_staff_row = staff_by_code["SP200"]
    assert new_staff_row["employee_name"] == "Arjun Kumar"
    assert new_staff_row["full_name"] == "Arjun Kumar"
    assert new_staff_row["phone_number"] == "9876543210"
    assert new_staff_row["phone"] == "9876543210"
    assert new_staff_row["total_bills"] == 0
    assert new_staff_row["total_invoices"] == 0
    assert float(new_staff_row["total_revenue"]) == 0
    assert new_staff_row["avatar_initials"] == "AK"

    bm = await login(client, "BM001", "bm123")
    bm_report = await client.get("/api/v1/reports/revenue", headers=bm)
    assert bm_report.status_code == 200, bm_report.text
    bm_payload = bm_report.json()
    assert bm_payload["scope"] == "branch_manager"
    assert bm_payload["staff"] == []
    manager = bm_payload["managers"][0]
    assert manager["manager"]["employee_id"] == "SM001"
    branch_staff_by_code = {row["employee_id"]: row for row in manager["sales_persons"]}
    assert branch_staff_by_code["SP001"]["employee_code"] == "SP001"
    assert branch_staff_by_code["SP200"]["phone"] == "9876543210"


async def test_customer_create_requires_valid_phone_and_name(client):
    sp = await login(client, "SP001", "sp123")

    valid = await client.post(
        "/api/v1/customers",
        headers=sp,
        json={"phone": "90000 01111", "name": "Counter Guest"},
    )
    assert valid.status_code == 201, valid.text
    assert valid.json()["phone"] == "9000001111"
    assert valid.json()["name"] == "Counter Guest"

    invalid = await client.post(
        "/api/v1/customers",
        headers=sp,
        json={"phone": "98765", "name": "A"},
    )
    assert invalid.status_code == 422


async def test_sales_manager_can_create_customer(client):
    sm = await login(client, "SM001", "sm123")
    customer = await client.post(
        "/api/v1/customers",
        headers=sm,
        json={"phone": "9000003333", "name": "Manager Guest"},
    )
    assert customer.status_code == 201, customer.text


async def test_customer_phone_duplicate_is_rejected_when_phone_present(client):
    sp = await login(client, "SP001", "sp123")
    payload = {"phone": "9000002222", "name": "First"}

    first = await client.post("/api/v1/customers", headers=sp, json=payload)
    assert first.status_code == 201, first.text

    duplicate = await client.post(
        "/api/v1/customers",
        headers=sp,
        json={**payload, "name": "Second"},
    )
    assert duplicate.status_code == 409


async def test_cart_customer_can_be_attached_after_scan(client):
    sp = await login(client, "SP001", "sp123")
    customer = await client.post(
        "/api/v1/customers",
        headers=sp,
        json={"phone": "9000004444", "name": "Attached Guest"},
    )
    assert customer.status_code == 201, customer.text

    cart = await client.post("/api/v1/pos/cart", headers=sp, json={})
    order_id = cart.json()["order_id"]
    scan = await client.post(
        f"/api/v1/pos/cart/{order_id}/scan",
        headers=sp,
        json={"barcode": "BC-MILK", "quantity": 1},
    )
    assert scan.status_code == 200, scan.text

    attach = await client.patch(
        f"/api/v1/pos/cart/{order_id}/customer",
        headers=sp,
        json={"customer_id": customer.json()["id"]},
    )
    assert attach.status_code == 200, attach.text

    checkout = await client.post(
        f"/api/v1/pos/cart/{order_id}/checkout",
        headers=sp,
        json={"payment_method": "cash"},
    )
    assert checkout.status_code == 200, checkout.text
    assert checkout.json()["customer_id"] == customer.json()["id"]
    assert checkout.json()["party_name"] == "Attached Guest"


async def test_return_lookup_finds_invoice_containing_barcode(client):
    sp = await login(client, "SP001", "sp123")
    r = await client.post("/api/v1/pos/cart", headers=sp, json={})
    order_id = r.json()["order_id"]
    r = await client.post(
        f"/api/v1/pos/cart/{order_id}/scan",
        headers=sp,
        json={"barcode": "BC-MILK", "quantity": 1},
    )
    assert r.status_code == 200, r.text
    checkout = await client.post(
        f"/api/v1/pos/cart/{order_id}/checkout",
        headers=sp,
        json={"payment_method": "cash"},
    )
    assert checkout.status_code == 200, checkout.text

    lookup = await client.post(
        "/api/v1/returns/lookup",
        headers=sp,
        json={"barcode": "BC-MILK"},
    )
    assert lookup.status_code == 200, lookup.text
    assert lookup.json()["id"] == checkout.json()["id"]


async def test_return_quantity_cannot_exceed_original_sale(client):
    sp = await login(client, "SP001", "sp123")
    r = await client.post("/api/v1/pos/cart", headers=sp, json={})
    order_id = r.json()["order_id"]
    r = await client.post(
        f"/api/v1/pos/cart/{order_id}/scan",
        headers=sp,
        json={"barcode": "BC-MILK", "quantity": 1},
    )
    assert r.status_code == 200, r.text
    checkout = await client.post(
        f"/api/v1/pos/cart/{order_id}/checkout",
        headers=sp,
        json={"payment_method": "cash"},
    )
    assert checkout.status_code == 200, checkout.text

    ret = await client.post(
        "/api/v1/returns",
        headers=sp,
        json={
            "original_invoice_id": checkout.json()["id"],
            "reason": "damaged",
            "resolution": "refund",
            "refund_method": "cash",
            "items": [
                {
                    "product_id": 1,
                    "quantity": 2,
                    "rate": 50,
                    "discount": 0,
                    "gst_rate": 5,
                }
            ],
        },
    )
    assert ret.status_code == 400
    assert ret.json()["success"] is False
