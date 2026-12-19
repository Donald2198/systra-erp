"""Ventas (cotizaciones, pedidos, entregas, facturación, comisiones), CRM y Punto de venta.

Flujo de venta: cotización → pedido confirmado (valida límite de crédito) → despacho (salida de inventario y asiento
Costo de ventas / Inventario) → factura de venta (asiento CxC / Ventas / IVA, del módulo de facturación) → cobro.
Punto de venta: cada ticket es una factura de contado con su cobro y su salida de inventario; el cierre de caja
compara el efectivo contado contra el esperado y registra el sobrante o faltante."""
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import audit
from ..core.errors import BusinessError, NotFound
from ..core.money import ZERO, D, money
from ..models import (BankAccount, Company, Invoice, Lead, Partner, PosOrder, PosSession, Pricelist, Product, SaleOrder,
                      SaleOrderLine, User)
from . import inventory as inv_svc
from . import invoicing, ledger


def compute_lines(db: Session, cid: int, doc, lines):
    """Calcula subtotales, impuestos y totales de líneas de pedido (mismas reglas que la facturación)."""
    taxes = invoicing._taxes(db, cid)
    untaxed = tax_total = ZERO
    for i, l in enumerate(lines):
        l.sequence = i
        q, price, disc = D(l.quantity), D(l.unit_price), D(l.discount_pct)
        if q <= 0:
            raise BusinessError(f"Línea {i + 1}: la cantidad debe ser mayor que cero")
        if price < 0 or not (0 <= disc <= 100):
            raise BusinessError(f"Línea {i + 1}: precio o descuento inválido")
        sub = money(q * price * (1 - disc / 100))
        t = ZERO
        for code in l.tax_codes or []:
            tax = taxes.get(code)
            if not tax or not tax.active:
                raise BusinessError(f"Impuesto '{code}' no existe o está inactivo")
            if tax.is_withholding:
                raise BusinessError(f"'{code}' es una retención: se aplica al pagar, no en la línea")
            t += money(sub * D(tax.rate) / 100)
        l.subtotal, l.tax_amount, l.total = sub, t, sub + t
        untaxed += sub
        tax_total += t
    doc.amount_untaxed, doc.amount_tax, doc.amount_total = money(untaxed), money(tax_total), money(untaxed + tax_total)


def _partner(db, cid, pid, role) -> Partner:
    p = db.get(Partner, pid)
    if not p or p.company_id != cid:
        raise NotFound("Tercero")
    if role == "customer" and not p.is_customer:
        raise BusinessError(f"{p.name} no está marcado como cliente")
    if role == "supplier" and not p.is_supplier:
        raise BusinessError(f"{p.name} no está marcado como proveedor")
    return p


# ------------------------------------------------------------------ pedidos de venta
def save_order(db: Session, company: Company, data: dict, so: SaleOrder | None = None, user_id=None, is_demo=False) -> SaleOrder:
    if so and so.state not in ("draft", "sent"):
        raise BusinessError("Solo se pueden modificar cotizaciones (borrador o enviadas)")
    partner = _partner(db, company.id, data["partner_id"], "customer")
    if not data.get("lines"):
        raise BusinessError("El pedido debe tener al menos una línea")
    d = data.get("date") or date.today()
    pl = None
    if data.get("pricelist_id"):
        pl = db.get(Pricelist, data["pricelist_id"])
        if not pl or pl.company_id != company.id:
            raise NotFound("Lista de precios")
    if not so:
        so = SaleOrder(company_id=company.id, number=inv_svc.next_number(db, SaleOrder, company.id, "COT", d), created_by=user_id,
                       is_demo=is_demo, invoice_ids=[])
    so.partner_id = partner.id
    so.date = d
    so.validity_date = data.get("validity_date")
    so.currency_code = data.get("currency_code") or "NIO"
    ledger.get_rate(db, company.id, so.currency_code, d)  # valida que exista tipo de cambio
    so.warehouse_id = inv_svc.get_warehouse(db, company.id, data.get("warehouse_id"), company).id
    so.branch_id = data.get("branch_id")
    so.pricelist_id = pl.id if pl else None
    so.salesperson_id = data.get("salesperson_id") or so.salesperson_id or user_id
    so.commission_pct = D(data.get("commission_pct") or 0)
    if not (0 <= so.commission_pct <= 100):
        raise BusinessError("Porcentaje de comisión inválido")
    so.lead_id = data.get("lead_id") or so.lead_id
    so.address = data.get("address") or partner.address
    so.notes = data.get("notes")
    so.lines.clear()
    db.flush()
    for l in data["lines"]:
        p = inv_svc.get_product(db, company.id, l["product_id"])
        disc = l.get("discount_pct")
        if disc is None:
            disc = pl.discount_pct if pl else 0
        price = l.get("unit_price")
        so.lines.append(SaleOrderLine(product_id=p.id, description=l.get("description") or p.name, quantity=D(l.get("quantity") or 1),
                                      unit_price=D(price if price is not None else p.sale_price), discount_pct=D(disc),
                                      tax_codes=l["tax_codes"] if l.get("tax_codes") is not None else (p.sale_tax_codes or [])))
    compute_lines(db, company.id, so, so.lines)
    if so.amount_total <= 0:
        raise BusinessError("El total del pedido debe ser mayor que cero")
    db.add(so)
    db.flush()
    return so


def _receivable_nio(db: Session, cid: int, partner_id: int) -> Decimal:
    return D(db.scalar(select(func.coalesce(func.sum(Invoice.amount_residual * Invoice.exchange_rate), 0)).where(
        Invoice.company_id == cid, Invoice.partner_id == partner_id, Invoice.state == "posted",
        Invoice.move_type.in_(("out_invoice", "out_debit")))))


def credit_check(db: Session, company: Company, so: SaleOrder) -> dict:
    p = so.partner
    limit = D(p.credit_limit)
    owed = _receivable_nio(db, company.id, p.id)
    open_orders = sum((D(o.amount_total) * ledger.get_rate(db, company.id, o.currency_code, o.date) for o in db.scalars(
        select(SaleOrder).where(SaleOrder.company_id == company.id, SaleOrder.partner_id == p.id, SaleOrder.state == "confirmed",
                                SaleOrder.invoice_status != "invoiced", SaleOrder.id != so.id))), ZERO)
    this = money(D(so.amount_total) * ledger.get_rate(db, company.id, so.currency_code, so.date))
    exposure = money(owed + open_orders + this)
    return {"limit": limit, "receivable": money(owed), "open_orders": money(open_orders), "this_order": this, "exposure": exposure,
            "exceeded": limit > 0 and exposure > limit}


def confirm_order(db: Session, company: Company, so: SaleOrder, user_id=None, override_credit=False) -> SaleOrder:
    if so.state not in ("draft", "sent"):
        raise BusinessError("El pedido ya fue confirmado o anulado")
    chk = credit_check(db, company, so)
    if chk["exceeded"] and not override_credit:
        raise BusinessError(f"El cliente excede su límite de crédito (C$ {chk['limit']:,.2f}): saldo pendiente C$ {chk['receivable']:,.2f} "
                            f"+ pedidos abiertos C$ {chk['open_orders']:,.2f} + este pedido C$ {chk['this_order']:,.2f}. "
                            "Un usuario con permiso de aprobación puede confirmarlo autorizando el exceso.", "credit_limit")
    if so.number.startswith("COT/"):
        so.number = so.number.replace("COT/", "PV/", 1)
    so.state = "confirmed"
    so.confirmed_at = date.today()
    if so.lead_id:
        lead = db.get(Lead, so.lead_id)
        if lead and lead.company_id == company.id and lead.stage not in ("won", "lost"):
            lead.stage, lead.probability, lead.closed_at = "won", 100, date.today()
    audit.log(db, "confirm", "SaleOrder", so.id, f"Pedido {so.number} confirmado por {so.amount_total:,.2f} {so.currency_code}"
              + (" (exceso de crédito autorizado)" if chk["exceeded"] else ""), company_id=company.id)
    db.flush()
    return so


def _refresh_status(so: SaleOrder):
    stock = [l for l in so.lines if l.product_id]
    delivered = [D(l.qty_delivered) for l in stock]
    if not any(d > 0 for d in delivered):
        so.delivery_status = "none"
    elif all(D(l.qty_delivered) >= D(l.quantity) for l in stock):
        so.delivery_status = "full"
    else:
        so.delivery_status = "partial"
    inv = [D(l.qty_invoiced) for l in so.lines]
    if not any(x > 0 for x in inv):
        so.invoice_status = "no"
    elif all(D(l.qty_invoiced) >= D(l.quantity) for l in so.lines):
        so.invoice_status = "invoiced"
    else:
        so.invoice_status = "partial"
    if so.state == "confirmed" and so.delivery_status == "full" and so.invoice_status == "invoiced":
        so.state = "done"


def deliver_order(db: Session, company: Company, so: SaleOrder, d: date | None = None, quantities: dict[int, Decimal] | None = None,
                  lots: dict[int, int] | None = None, user_id=None):
    """Despacha lo pendiente (o las cantidades indicadas por línea). Servicios y consumibles se marcan entregados."""
    if so.state not in ("confirmed",):
        raise BusinessError("Confirme el pedido antes de despacharlo")
    d = d or date.today()
    wh = inv_svc.get_warehouse(db, company.id, so.warehouse_id, company)
    items = []
    for l in so.lines:
        pending = D(l.quantity) - D(l.qty_delivered)
        q = D(quantities.get(l.id, 0)) if quantities is not None else pending
        if q <= 0:
            continue
        if q > pending:
            raise BusinessError(f"{l.description}: no puede despachar más de lo pendiente ({pending:,.2f})")
        p = db.get(Product, l.product_id)
        items.append({"product": p, "quantity": q, "lot_id": (lots or {}).get(l.id), "line": l})
    if not items:
        raise BusinessError("No hay cantidades pendientes de despacho")
    pk = inv_svc.deliver(db, company, wh, d, items, partner=so.partner, reference=so.number, origin_model="SaleOrder", origin_id=so.id,
                         description=f"Despacho {so.number}", address=so.address, branch_id=so.branch_id, is_demo=so.is_demo,
                         user_id=user_id)
    for it in items:
        it["line"].qty_delivered = D(it["line"].qty_delivered) + D(it["quantity"])
    _refresh_status(so)
    db.flush()
    return pk


def invoice_order(db: Session, company: Company, so: SaleOrder, d: date | None = None, post=True, user_id=None) -> Invoice:
    """Factura lo despachado pendiente de facturar (almacenables) y lo pedido pendiente (servicios/consumibles)."""
    if so.state not in ("confirmed", "done"):
        raise BusinessError("Confirme el pedido antes de facturarlo")
    d = d or date.today()
    lines, todo = [], []
    for l in so.lines:
        p = db.get(Product, l.product_id)
        base = D(l.qty_delivered) if p.kind == "product" else D(l.quantity)
        q = base - D(l.qty_invoiced)
        if q <= 0:
            continue
        lines.append({"description": l.description, "account_id": inv_svc.income_account(db, company, p).id, "quantity": q,
                      "unit_price": l.unit_price, "discount_pct": l.discount_pct, "tax_codes": l.tax_codes, "product_ref": p.code,
                      "product_id": p.id})
        todo.append((l, q))
    if not lines:
        raise BusinessError("No hay cantidades por facturar: despache primero la mercadería")
    inv = invoicing.save_invoice(db, company, {"move_type": "out_invoice", "partner_id": so.partner_id, "date": d,
                                               "currency_code": so.currency_code, "branch_id": so.branch_id, "lines": lines,
                                               "warehouse_id": so.warehouse_id, "source_model": "SaleOrder", "source_id": so.id,
                                               "notes": f"Pedido de venta {so.number} (mercadería despachada desde el pedido)"},
                                 user_id=user_id, is_demo=so.is_demo)
    if post:
        invoicing.post_invoice(db, company, inv, user_id)
    for l, q in todo:
        l.qty_invoiced = D(l.qty_invoiced) + q
    so.invoice_ids = list(so.invoice_ids or []) + [inv.id]
    _refresh_status(so)
    db.flush()
    return inv


def cancel_order(db: Session, so: SaleOrder):
    if so.state == "cancelled":
        raise BusinessError("El pedido ya está anulado")
    if any(D(l.qty_delivered) > 0 or D(l.qty_invoiced) > 0 for l in so.lines):
        raise BusinessError("El pedido tiene despachos o facturas: anule primero esos documentos")
    so.state = "cancelled"
    db.flush()


def commissions(db: Session, cid: int, date_from: date, date_to: date) -> list[dict]:
    """Comisiones sobre lo facturado (sin IVA, en C$) por vendedor, según el % de cada pedido."""
    out: dict[int | None, dict] = {}
    for so in db.scalars(select(SaleOrder).where(SaleOrder.company_id == cid, SaleOrder.state.in_(("confirmed", "done")))):
        for iid in so.invoice_ids or []:
            inv = db.get(Invoice, iid)
            if not inv or inv.state != "posted" or not (date_from <= inv.date <= date_to):
                continue
            base = money(D(inv.amount_untaxed) * D(inv.exchange_rate))
            r = out.setdefault(so.salesperson_id, {"salesperson_id": so.salesperson_id, "orders": set(), "base": ZERO, "commission": ZERO,
                                                    "collected_base": ZERO})
            r["orders"].add(so.id)
            r["base"] += base
            r["commission"] += money(base * D(so.commission_pct) / 100)
            if inv.payment_state == "paid":
                r["collected_base"] += base
    users = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_([k for k in out if k])))} if out else {}
    return [{**r, "orders": len(r["orders"]), "salesperson": users.get(r["salesperson_id"], "Sin vendedor"),
             "base": money(r["base"]), "commission": money(r["commission"]), "collected_base": money(r["collected_base"])}
            for r in out.values()]


# ------------------------------------------------------------------ CRM
STAGES = {"new": ("Nuevo", 10), "qualified": ("Calificado", 30), "proposal": ("Propuesta", 50), "negotiation": ("Negociación", 75),
          "won": ("Ganado", 100), "lost": ("Perdido", 0)}


def save_lead(db: Session, company: Company, data: dict, lead: Lead | None = None, user_id=None, is_demo=False) -> Lead:
    if not (data.get("name") or "").strip():
        raise BusinessError("Indique el nombre de la oportunidad")
    if data.get("partner_id"):
        p = db.get(Partner, data["partner_id"])
        if not p or p.company_id != company.id:
            raise NotFound("Tercero")
    lead = lead or Lead(company_id=company.id, owner_id=user_id, is_demo=is_demo)
    old_stage = lead.stage
    for f in ("name", "partner_id", "contact_name", "email", "phone", "expected_revenue", "owner_id", "source", "expected_close",
              "next_activity", "next_activity_date", "notes"):
        if f in data:
            setattr(lead, f, data[f])
    stage = data.get("stage") or lead.stage or "new"
    if stage not in STAGES:
        raise BusinessError("Etapa inválida")
    if stage == "lost" and not (data.get("lost_reason") or lead.lost_reason):
        raise BusinessError("Indique el motivo por el que se perdió la oportunidad")
    lead.stage = stage
    lead.lost_reason = data.get("lost_reason", lead.lost_reason)
    if data.get("probability") is not None:
        lead.probability = int(data["probability"])
    elif stage != old_stage:
        lead.probability = STAGES[stage][1]
    if not (0 <= int(lead.probability or 0) <= 100):
        raise BusinessError("La probabilidad debe estar entre 0 y 100")
    lead.closed_at = date.today() if stage in ("won", "lost") else None
    if D(lead.expected_revenue or 0) < 0:
        raise BusinessError("El ingreso esperado no puede ser negativo")
    db.add(lead)
    db.flush()
    return lead


def lead_to_quotation(db: Session, company: Company, lead: Lead, user_id=None) -> SaleOrder:
    if lead.sale_order_id:
        raise BusinessError("La oportunidad ya tiene una cotización")
    partner = lead.partner
    if not partner:
        n = db.scalar(select(func.count()).select_from(Partner).where(Partner.company_id == company.id)) + 1
        while db.scalar(select(Partner.id).where(Partner.company_id == company.id, Partner.code == f"C{n:05d}")):
            n += 1
        partner = Partner(company_id=company.id, code=f"C{n:05d}", name=lead.contact_name or lead.name, email=lead.email,
                          phone=lead.phone, is_customer=True, person_type="natural", is_demo=lead.is_demo)
        db.add(partner)
        db.flush()
        lead.partner_id = partner.id
    elif not partner.is_customer:
        partner.is_customer = True
    so = SaleOrder(company_id=company.id, number=inv_svc.next_number(db, SaleOrder, company.id, "COT"), partner_id=partner.id,
                   date=date.today(), warehouse_id=inv_svc.default_warehouse(db, company).id, salesperson_id=lead.owner_id or user_id,
                   lead_id=lead.id, state="draft", created_by=user_id, is_demo=lead.is_demo, invoice_ids=[],
                   notes=f"Generada desde la oportunidad «{lead.name}»", address=partner.address)
    db.add(so)
    db.flush()
    lead.sale_order_id = so.id
    if lead.stage in ("new", "qualified"):
        lead.stage, lead.probability = "proposal", STAGES["proposal"][1]
    db.flush()
    return so


def pipeline(db: Session, cid: int) -> dict:
    rows = db.execute(select(Lead.stage, func.count(), func.coalesce(func.sum(Lead.expected_revenue), 0),
                             func.coalesce(func.sum(Lead.expected_revenue * Lead.probability / 100), 0))
                      .where(Lead.company_id == cid).group_by(Lead.stage)).all()
    by = {s: {"stage": s, "label": STAGES[s][0], "count": 0, "amount": ZERO, "weighted": ZERO} for s in STAGES}
    for s, c, a, w in rows:
        if s in by:
            by[s].update(count=c, amount=money(a), weighted=money(w))
    open_ = [v for k, v in by.items() if k not in ("won", "lost")]
    won, lost = by["won"]["count"], by["lost"]["count"]
    return {"stages": list(by.values()), "open_amount": money(sum((v["amount"] for v in open_), ZERO)),
            "weighted": money(sum((v["weighted"] for v in open_), ZERO)),
            "win_rate": round(won * 100 / (won + lost), 1) if won + lost else None}


# ------------------------------------------------------------------ punto de venta
def walk_in_customer(db: Session, company: Company, is_demo=False) -> Partner:
    p = db.scalar(select(Partner).where(Partner.company_id == company.id, Partner.code == "CONTADO"))
    if not p:
        p = Partner(company_id=company.id, code="CONTADO", name="Cliente de contado", is_customer=True, person_type="natural",
                    notes="Cliente genérico para ventas de mostrador (punto de venta)", is_demo=False)
        db.add(p)
        db.flush()
    return p


def open_session(db: Session, company: Company, data: dict, user_id=None, is_demo=False) -> PosSession:
    cash = db.get(BankAccount, data["cash_account_id"])
    if not cash or cash.company_id != company.id or not cash.active:
        raise NotFound("Caja")
    if cash.currency_code != "NIO":
        raise BusinessError("La caja del punto de venta debe ser en córdobas")
    if db.scalar(select(PosSession.id).where(PosSession.company_id == company.id, PosSession.cash_account_id == cash.id,
                                             PosSession.state == "open")):
        raise BusinessError(f"La caja {cash.name} ya tiene una sesión abierta: ciérrela antes de abrir otra")
    card = None
    if data.get("card_account_id"):
        card = db.get(BankAccount, data["card_account_id"])
        if not card or card.company_id != company.id:
            raise NotFound("Cuenta para tarjetas")
    wh = inv_svc.get_warehouse(db, company.id, data.get("warehouse_id"), company)
    d = data.get("date") or date.today()
    ledger.check_period_open(db, company.id, d)
    opening = money(data.get("opening_cash") or 0)
    if opening < 0:
        raise BusinessError("El fondo inicial no puede ser negativo")
    s = PosSession(company_id=company.id, number=inv_svc.next_number(db, PosSession, company.id, "POS", d), cash_account_id=cash.id,
                   card_account_id=card.id if card else None, warehouse_id=wh.id, branch_id=data.get("branch_id") or cash.branch_id,
                   opened_by=user_id, date=d, opening_cash=opening, expected_cash=opening, state="open", is_demo=is_demo)
    db.add(s)
    db.flush()
    return s


def pos_settings(company: Company) -> dict:
    cfg = dict((company.settings or {}).get("pos") or {})
    return {"max_discount_pct": D(cfg.get("max_discount_pct", 10)), "allow_credit": bool(cfg.get("allow_credit", True))}


def user_can(db: Session, company: Company, user: User | None, perm: str) -> bool:
    if not user or not user.active:
        return False
    if user.is_superadmin:
        return True
    from ..models import UserCompany

    m = db.scalar(select(UserCompany).where(UserCompany.user_id == user.id, UserCompany.company_id == company.id))
    return bool(m and perm in (m.role.permissions or []))


def authorize(db: Session, company: Company, user_id, perm: str, what: str, authorization: dict | None) -> int:
    """Devuelve el usuario que autoriza la operación: el propio cajero si tiene el permiso o un supervisor que confirma con
    su correo y contraseña. Lanza error si nadie autorizado la respalda."""
    me = db.get(User, user_id) if user_id else None
    if user_can(db, company, me, perm):
        return me.id
    if authorization and authorization.get("email") and authorization.get("password"):
        from ..core.security import verify_password

        sup = db.scalar(select(User).where(func.lower(User.email) == authorization["email"].strip().lower()))
        if not sup or not verify_password(authorization["password"], sup.password_hash):
            raise BusinessError("Las credenciales del supervisor no son válidas", "pos_authorization")
        if not user_can(db, company, sup, perm):
            raise BusinessError(f"{sup.full_name} no tiene permiso para autorizar {what}", "pos_authorization")
        audit.log(db, "authorize", "PosOrder", None, f"{sup.full_name} autorizó {what}", company_id=company.id)
        return sup.id
    raise BusinessError(f"Se requiere autorización de un supervisor para {what}", "pos_authorization")


def pos_sale(db: Session, company: Company, s: PosSession, data: dict, user_id=None) -> PosOrder:
    """Ticket de venta: factura (documento fiscal) contabilizada + cobros (efectivo, tarjeta, transferencia o combinados) +
    salida de inventario. A crédito, la factura queda pendiente en cuentas por cobrar del cliente."""
    if s.state != "open":
        raise BusinessError("La sesión de caja está cerrada")
    if not data.get("lines"):
        raise BusinessError("El ticket no tiene productos")
    cfg = pos_settings(company)
    payments = [dict(p) for p in (data.get("payments") or []) if D(p.get("amount") or 0) > 0]
    credit = bool(data.get("credit"))
    if not payments and not credit:  # compatibilidad: una sola forma de pago
        method = data.get("payment_method") or "cash"
        if method == "credit":
            credit = True
        else:
            paid = data.get("amount_paid")
            payments = [{"method": method, "amount": paid if paid not in (None, "") else 0, "auto": paid in (None, "")}]
    for p in payments:
        if p.get("method") not in ("cash", "card", "transfer"):
            raise BusinessError("Forma de pago inválida")
        if p["method"] != "cash" and not s.card_account_id:
            raise BusinessError("La sesión no tiene cuenta bancaria para cobros con tarjeta o transferencia")
    partner = db.get(Partner, data["partner_id"]) if data.get("partner_id") else walk_in_customer(db, company, s.is_demo)
    if not partner or partner.company_id != company.id:
        raise NotFound("Cliente")
    if not partner.is_customer:
        raise BusinessError(f"{partner.name} no está marcado como cliente")
    d = s.date if s.is_demo else date.today()
    authorized_by = None
    lines, items, tlines = [], [], []
    max_disc = ZERO
    for l in data["lines"]:
        p = inv_svc.get_product(db, company.id, l["product_id"])
        if not p.active:
            raise BusinessError(f"El producto {p.code} está inactivo")
        q = D(l.get("quantity") or 1)
        if q <= 0:
            raise BusinessError(f"Cantidad inválida para {p.code}")
        price = D(l["unit_price"]) if l.get("unit_price") is not None else D(p.sale_price)
        disc = D(l.get("discount_pct") or 0)
        eff = disc
        if D(p.sale_price) > 0 and price < D(p.sale_price):  # precio rebajado = descuento efectivo
            eff = 100 - (price * (100 - disc) / D(p.sale_price))
        max_disc = max(max_disc, eff)
        lines.append({"description": p.name, "account_id": inv_svc.income_account(db, company, p).id, "quantity": q, "unit_price": price,
                      "discount_pct": disc, "tax_codes": p.sale_tax_codes or [], "product_ref": p.code, "product_id": p.id})
        items.append({"product": p, "quantity": q})
        tlines.append({"product_id": p.id, "code": p.code, "name": p.name, "quantity": str(q), "unit_price": str(price),
                       "discount_pct": str(disc), "uom": p.uom})
    if max_disc > cfg["max_discount_pct"]:
        authorized_by = authorize(db, company, user_id, "pos.discount", f"un descuento de {max_disc:,.1f} % (límite "
                                  f"{cfg['max_discount_pct']:,.1f} %)", data.get("authorization"))
    number = inv_svc.next_number(db, PosOrder, company.id, f"{s.number.split('/')[0]}T", d)
    inv = invoicing.save_invoice(db, company, {"move_type": "out_invoice", "partner_id": partner.id, "date": d,
                                               "due_date": None if credit else d, "branch_id": s.branch_id, "lines": lines,
                                               "warehouse_id": s.warehouse_id, "source_model": "PosOrder",
                                               "notes": f"Ticket {number} (punto de venta)"}, user_id=user_id, is_demo=s.is_demo)
    total = D(inv.amount_total)
    for p in payments:
        if p.get("auto"):  # sin monto indicado: se cobra el total con la forma de pago elegida
            p["amount"] = total
    noncash = money(sum((D(p["amount"]) for p in payments if p["method"] != "cash"), ZERO))
    cash_given = money(sum((D(p["amount"]) for p in payments if p["method"] == "cash"), ZERO))
    if noncash > total:
        raise BusinessError(f"Los cobros con tarjeta/transferencia (C$ {noncash:,.2f}) exceden el total (C$ {total:,.2f})")
    cash_needed = money(total - noncash)
    if cash_given >= cash_needed:
        cash_applied, change = cash_needed, money(cash_given - cash_needed)
    else:
        cash_applied, change = cash_given, ZERO
    on_credit = money(total - noncash - cash_applied)
    if on_credit > 0:
        if not credit:
            raise BusinessError(f"Lo recibido (C$ {noncash + cash_given:,.2f}) es menor que el total (C$ {total:,.2f}). "
                                "Complete el pago o registre la venta a crédito.")
        if not cfg["allow_credit"]:
            raise BusinessError("Las ventas a crédito en el punto de venta están desactivadas")
        if partner.code == "CONTADO":
            raise BusinessError("Para vender a crédito seleccione un cliente registrado")
        authorized_by = authorize(db, company, user_id, "pos.credit", "una venta a crédito", data.get("authorization")) or authorized_by
        if D(partner.credit_limit) > 0:
            owed = _receivable_nio(db, company.id, partner.id)
            if owed + on_credit > D(partner.credit_limit):
                raise BusinessError(f"El cliente excedería su límite de crédito (C$ {D(partner.credit_limit):,.2f}): saldo actual "
                                    f"C$ {owed:,.2f} + esta venta C$ {on_credit:,.2f}")
    wh = inv_svc.get_warehouse(db, company.id, s.warehouse_id)
    invoicing.post_invoice(db, company, inv, user_id)
    pk = inv_svc.deliver(db, company, wh, d, items, partner=partner, reference=number, origin_model="PosOrder", origin_id=None,
                         description=f"Venta mostrador {number}", branch_id=s.branch_id, is_demo=s.is_demo, user_id=user_id)
    if pk:
        pk.shipping_state = "delivered"
        pk.delivered_at = datetime.now(timezone.utc)
        pk.received_by = "Entrega en mostrador"
    applied = [("cash", cash_applied)] + [(p["method"], money(p["amount"])) for p in payments if p["method"] != "cash"]
    pay_rows, first_pay = [], None
    for method, amt in applied:
        if amt <= 0:
            continue
        bank_id = s.cash_account_id if method == "cash" else s.card_account_id
        pay = invoicing.register_payment(db, company, {"payment_type": "inbound", "partner_id": partner.id, "bank_account_id": bank_id,
                                                       "date": d, "allocations": [{"invoice_id": inv.id, "amount": amt}],
                                                       "apply_withholdings": False, "method": method, "reference": number,
                                                       "branch_id": s.branch_id}, user_id, is_demo=s.is_demo)
        first_pay = first_pay or pay
        pay_rows.append({"method": method, "amount": str(amt), "payment_id": pay.id})
    if change > 0:
        pay_rows.append({"method": "change", "amount": str(change)})
    methods = {r["method"] for r in pay_rows if r["method"] != "change"}
    pm = "credit" if not methods else (methods.pop() if len(methods) == 1 and on_credit == 0 else "mixed")
    o = PosOrder(company_id=company.id, session_id=s.id, number=number, partner_id=partner.id, date=d, payment_method=pm,
                 amount_untaxed=inv.amount_untaxed, amount_tax=inv.amount_tax, amount_total=total,
                 amount_paid=money(cash_given + noncash), change=change, invoice_id=inv.id,
                 payment_id=first_pay.id if first_pay else None, picking_id=pk.id if pk else None, lines=tlines, payments=pay_rows,
                 state="credit" if on_credit > 0 else "paid", authorized_by=authorized_by, created_by=user_id, is_demo=s.is_demo)
    db.add(o)
    db.flush()
    inv.source_id = o.id
    if pk:
        pk.origin_id = o.id
        from ..models import StockMove
        for m in db.scalars(select(StockMove).where(StockMove.company_id == company.id, StockMove.reference == number,
                                                    StockMove.origin_model == "PosOrder")):
            m.origin_id = o.id
    s.cash_sales = money(D(s.cash_sales) + cash_applied)
    s.other_sales = money(D(s.other_sales) + noncash)
    s.expected_cash = money(D(s.opening_cash) + D(s.cash_sales))
    db.flush()
    return o


def pos_return(db: Session, company: Company, o: PosOrder, data: dict, user_id=None):
    """Devolución autorizada de un ticket: reingreso a bodega (o a productos dañados), nota de crédito y reembolso desde la
    caja de la sesión abierta (efectivo) o la cuenta de tarjetas. data: lines[{product_id, quantity, condition}], reason,
    refund_method (cash/card/transfer/credit = saldo a favor), session_id (sesión abierta desde la que se reembolsa)."""
    from . import returns as ret_svc

    if o.state == "cancelled":
        raise BusinessError("El ticket está anulado")
    inv = db.get(Invoice, o.invoice_id)
    authorized_by = authorize(db, company, user_id, "returns.write", "una devolución del punto de venta", data.get("authorization"))
    s = db.get(PosSession, data.get("session_id") or o.session_id)
    if not s or s.company_id != company.id:
        raise NotFound("Sesión de caja")
    method = data.get("refund_method") or "cash"
    if method not in ("cash", "card", "transfer", "credit"):
        raise BusinessError("Forma de reembolso inválida")
    if method != "credit" and s.state != "open":
        raise BusinessError("Para reembolsar abra una sesión de caja (o deje el monto como saldo a favor del cliente)")
    if method in ("card", "transfer") and not s.card_account_id:
        raise BusinessError("La sesión no tiene cuenta para reembolsos con tarjeta o transferencia")
    by_product = {}
    for l in inv.lines:
        if l.product_id:
            by_product.setdefault(l.product_id, l)
    lines = []
    for x in data.get("lines") or []:
        il = by_product.get(int(x["product_id"]))
        if not il:
            raise BusinessError("El producto no está en el ticket")
        lines.append({"invoice_line_id": il.id, "quantity": x.get("quantity"), "condition": x.get("condition") or "good"})
    refund = None
    if method != "credit":
        refund = {"bank_account_id": s.cash_account_id if method == "cash" else s.card_account_id, "method": method,
                  "reference": o.number}
    r = ret_svc.sale_return(db, company, {"invoice_id": inv.id, "date": s.date if s.is_demo else date.today(),
                                          "reason": data.get("reason") or "return", "notes": data.get("notes"),
                                          "lines": lines, "refund": refund, "pos_order_id": o.id}, user_id)
    note = db.get(Invoice, r.credit_note_id)
    refunded = money(D(note.amount_total) - D(note.amount_residual)) if refund else ZERO
    from ..models import Payment
    cash_refund = ZERO
    if method == "cash" and refund:
        cash_refund = money(sum((D(p.amount) for p in db.scalars(select(Payment).where(
            Payment.company_id == company.id, Payment.payment_type == "outbound", Payment.reference == o.number,
            Payment.notes == f"Reembolso de la devolución {r.number}"))), ZERO))
        s.cash_sales = money(D(s.cash_sales) - cash_refund)
        s.expected_cash = money(D(s.opening_cash) + D(s.cash_sales))
    elif refund:
        s.other_sales = money(D(s.other_sales) - refunded)
    done = ret_svc.returned_qty(db, inv.id)
    full = all(done.get(l.id, ZERO) >= D(l.quantity) for l in inv.lines if l.product_id)
    o.state = "refunded" if full else "partial_ref"
    audit.log(db, "refund", "PosOrder", o.id, f"Devolución {r.number} del ticket {o.number}: nota {note.number}, reembolso "
              f"{refunded:,.2f} ({method}) autorizado por usuario {authorized_by}", company_id=company.id)
    db.flush()
    return r


def close_session(db: Session, company: Company, s: PosSession, counted, notes=None, user_id=None) -> PosSession:
    """Arqueo de cierre: diferencia contra el efectivo esperado → Sobrante de caja / Faltante de caja."""
    if s.state != "open":
        raise BusinessError("La sesión ya está cerrada")
    counted = money(counted)
    if counted < 0:
        raise BusinessError("El efectivo contado no puede ser negativo")
    s.expected_cash = money(D(s.opening_cash) + D(s.cash_sales))
    diff = money(counted - D(s.expected_cash))
    cash = db.get(BankAccount, s.cash_account_id)
    d = s.date if s.is_demo else date.today()
    if diff != 0:
        acc = inv_svc.ops_account(db, company, "cash_over" if diff > 0 else "cash_short")
        amounts = {cash.account_id: diff, acc.id: -diff}
        jt = "cash" if cash.kind == "cash" else "bank"
        lines = [{"account_id": a, "description": f"Arqueo {s.number}", "debit": v if v > 0 else ZERO, "credit": -v if v < 0 else ZERO}
                 for a, v in amounts.items()]
        e = ledger.create_and_post(db, company.id, date_=d, description=f"{'Sobrante' if diff > 0 else 'Faltante'} de caja - cierre {s.number}",
                                   lines=lines, journal_id=cash.journal_id, journal_type=jt, reference=s.number, origin="pos",
                                   origin_model="PosSession", origin_id=s.id, branch_id=s.branch_id, is_demo=s.is_demo, user_id=user_id)
        s.difference_entry_id = e.id
    s.counted_cash, s.difference, s.state = counted, diff, "closed"
    s.closed_at, s.closed_by, s.notes = datetime.now(timezone.utc), user_id, notes
    audit.log(db, "close", "PosSession", s.id, f"Cierre de caja {s.number}: esperado {s.expected_cash:,.2f}, contado {counted:,.2f}, "
              f"diferencia {diff:,.2f}", company_id=company.id)
    db.flush()
    return s
