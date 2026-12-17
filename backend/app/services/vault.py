"""Caja de resguardo: bóvedas, ingresos/retiros contra caja o banco, fondos en custodia y arqueos por denominación.

Cada bóveda tiene su propia cuenta contable de efectivo; su saldo en libros es el saldo de esa cuenta.
Un arqueo aprobado contabiliza la diferencia: sobrante a "Sobrante de caja" (71104000) y faltante a
"Faltantes de caja" (64109000, creada por SyStra si no existe).
"""
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import audit
from ..core.errors import BusinessError, NotFound
from ..core.money import ZERO, D, money
from ..models import Account, BankAccount, Company, JournalLine, Partner, Vault, VaultCount, VaultMovement
from . import ledger
from .finance import ensure_account
from .setup import account_by_code

DENOMINATIONS = {
    "NIO": {"bills": ["1000", "500", "200", "100", "50", "20", "10"], "coins": ["10", "5", "1", "0.50", "0.25", "0.10", "0.05"]},
    "USD": {"bills": ["100", "50", "20", "10", "5", "2", "1"], "coins": ["1", "0.50", "0.25", "0.10", "0.05", "0.01"]},
}
SURPLUS_CODE = "71104000"  # Sobrante de caja (catálogo original)


def book_balance(db: Session, vault: Vault, as_of: date | None = None) -> Decimal:
    """Saldo en libros de la bóveda en su moneda (para USD usa el monto en moneda extranjera)."""
    col = JournalLine.amount_currency if vault.currency_code != "NIO" else (JournalLine.debit - JournalLine.credit)
    q = select(func.coalesce(func.sum(col), 0)).where(JournalLine.company_id == vault.company_id, JournalLine.account_id == vault.account_id,
                                                     JournalLine.posted.is_(True))
    if as_of:
        q = q.where(JournalLine.date <= as_of)
    return money(db.scalar(q))


def create_vault(db: Session, cid: int, data: dict, is_demo=False) -> Vault:
    cur = data.get("currency_code") or "NIO"
    if cur not in DENOMINATIONS:
        raise BusinessError("Moneda no soportada para bóveda")
    if not data.get("name"):
        raise BusinessError("Indique el nombre de la bóveda")
    if data.get("account_id"):
        acc = db.get(Account, data["account_id"])
        if not acc or acc.company_id != cid or acc.is_group or acc.account_type != "asset_cash":
            raise BusinessError("La cuenta de la bóveda debe ser una cuenta de detalle de efectivo")
        if db.scalar(select(Vault.id).where(Vault.company_id == cid, Vault.account_id == acc.id)):
            raise BusinessError("Esa cuenta ya está asignada a otra bóveda")
    else:  # crea una subcuenta propia bajo 111 Efectivo: 111060NN
        parent = account_by_code(db, cid, "111")
        if not parent:
            raise BusinessError("No existe el grupo 111 Efectivo y equivalentes para crear la cuenta de la bóveda")
        n = 1
        while account_by_code(db, cid, f"111060{n:02d}"):
            n += 1
        acc = Account(company_id=cid, code=f"111060{n:02d}", name=f"{data['name'] if data['name'].lower().startswith('bóveda') else 'Bóveda ' + data['name']} {'M.E.' if cur != 'NIO' else 'M.N.'}",
                      level=4, parent_id=parent.id, is_group=False, account_type="asset_cash", account_class="asset", nature="debit",
                      currency_code=cur if cur != "NIO" else None, notes="Cuenta de caja de resguardo creada por SyStra")
        db.add(acc)
        db.flush()
    v = Vault(company_id=cid, name=data["name"], currency_code=cur, account_id=acc.id, branch_id=data.get("branch_id"),
              custodian_id=data.get("custodian_id"), max_amount=money(data.get("max_amount") or 0), location=data.get("location"),
              is_demo=is_demo)
    db.add(v)
    db.flush()
    return v


def register_movement(db: Session, company: Company, vault: Vault, data: dict, user_id=None, is_demo=False) -> VaultMovement:
    direction = data.get("direction")
    if direction not in ("in", "out"):
        raise BusinessError("Indique si es ingreso (in) o retiro (out)")
    amount = money(data.get("amount") or 0)
    if amount <= 0:
        raise BusinessError("El monto debe ser mayor que cero")
    if not vault.active:
        raise BusinessError("La bóveda está inactiva")
    d = data.get("date") or date.today()
    counterpart = data.get("counterpart") or "bank"
    bank = partner = None
    if counterpart == "bank":
        bank = db.get(BankAccount, data.get("bank_account_id"))
        if not bank or bank.company_id != company.id:
            raise NotFound("Caja o banco de contrapartida")
        if bank.currency_code != vault.currency_code:
            raise BusinessError(f"La caja/banco debe estar en {vault.currency_code}, la moneda de la bóveda")
        other = bank.account_id
    elif counterpart == "custody":
        partner = db.get(Partner, data.get("custody_partner_id")) if data.get("custody_partner_id") else None
        if partner and partner.company_id != company.id:
            raise NotFound("Tercero")
        other = ensure_account(db, company.id, "custody").id
    else:
        raise BusinessError("Contrapartida inválida (bank o custody)")
    bal = book_balance(db, vault)
    if direction == "out" and amount > bal:
        raise BusinessError(f"Fondos insuficientes en la bóveda: saldo en libros {bal:,.2f} {vault.currency_code}")
    warning = None
    if direction == "in" and D(vault.max_amount) and bal + amount > D(vault.max_amount):
        warning = f"El saldo supera el tope asegurado de la bóveda ({D(vault.max_amount):,.2f})"
    desc = data.get("description") or (f"{'Ingreso a' if direction == 'in' else 'Retiro de'} bóveda {vault.name}"
                                       + (f" — custodia de {partner.name}" if partner else ""))
    vline = {"account_id": vault.account_id, "description": desc}
    oline = {"account_id": other, "description": desc, "partner_id": partner.id if partner else None}
    if direction == "in":
        vline["debit"], oline["credit"] = amount, amount
    else:
        vline["credit"], oline["debit"] = amount, amount
    entry = ledger.create_and_post(db, company.id, date_=d, description=desc, journal_type="cash", reference=data.get("reference"),
                                   currency_code=vault.currency_code, branch_id=vault.branch_id, origin="vault", origin_model="Vault",
                                   origin_id=vault.id, is_demo=is_demo, user_id=user_id, company_currency=company.currency_code,
                                   lines=[vline, oline])
    m = VaultMovement(company_id=company.id, vault_id=vault.id, date=d, direction=direction, amount=amount, counterpart=counterpart,
                      bank_account_id=bank.id if bank else None, custody_partner_id=partner.id if partner else None,
                      description=desc, reference=data.get("reference"), entry_id=entry.id, user_id=user_id, is_demo=is_demo)
    db.add(m)
    db.flush()
    audit.log(db, "create", "VaultMovement", m.id, f"{desc}: {amount:,.2f} {vault.currency_code}", company_id=company.id)
    m.warning = warning  # atributo transitorio para la respuesta
    return m


def _count_total(cur: str, denominations: dict) -> Decimal:
    valid = set(DENOMINATIONS[cur]["bills"]) | set(DENOMINATIONS[cur]["coins"])
    total = ZERO
    for k, qty in (denominations or {}).items():
        den = k.split(":")[-1]  # "bill:10" / "coin:10" distingue billete y moneda de igual valor
        if den not in valid:
            raise BusinessError(f"Denominación no válida para {cur}: {den}")
        q = int(qty or 0)
        if q < 0:
            raise BusinessError("Las cantidades no pueden ser negativas")
        total += D(den) * q
    return money(total)


def save_count(db: Session, vault: Vault, data: dict, count: VaultCount | None = None, user_id=None, is_demo=False) -> VaultCount:
    if count and count.state != "draft":
        raise BusinessError("El arqueo ya fue aprobado y no se puede modificar")
    d = data.get("date") or date.today()
    dens = {k: int(v or 0) for k, v in (data.get("denominations") or {}).items() if int(v or 0)}
    counted = _count_total(vault.currency_code, dens)
    book = book_balance(db, vault, d)
    if count is None:
        count = VaultCount(company_id=vault.company_id, vault_id=vault.id, counted_by=user_id, is_demo=is_demo)
        db.add(count)
    count.date, count.denominations, count.counted, count.book_balance = d, dens, counted, book
    count.difference = money(counted - book)
    count.witness, count.notes = data.get("witness"), data.get("notes")
    db.flush()
    return count


def approve_count(db: Session, company: Company, count: VaultCount, user_id=None) -> VaultCount:
    if count.state != "draft":
        raise BusinessError("El arqueo ya fue aprobado")
    vault = db.get(Vault, count.vault_id)
    if count.counted_by and count.counted_by == user_id and not (company.settings or {}).get("vault_self_approve"):
        raise BusinessError("Control dual: el arqueo debe aprobarlo una persona distinta de quien lo realizó")
    # recalcula contra libros a la fecha del arqueo por si hubo movimientos posteriores al borrador
    count.book_balance = book_balance(db, vault, count.date)
    count.difference = money(D(count.counted) - D(count.book_balance))
    diff = D(count.difference)
    if diff != 0:
        desc = f"{'Sobrante' if diff > 0 else 'Faltante'} en arqueo de bóveda {vault.name} del {count.date:%d/%m/%Y}"
        if diff > 0:
            other = account_by_code(db, company.id, SURPLUS_CODE)
            if not other:
                raise BusinessError(f"No existe la cuenta {SURPLUS_CODE} Sobrante de caja")
            lines = [{"account_id": vault.account_id, "debit": diff, "description": desc}, {"account_id": other.id, "credit": diff, "description": desc}]
        else:
            other = ensure_account(db, company.id, "cash_shortage")
            lines = [{"account_id": other.id, "debit": -diff, "description": desc}, {"account_id": vault.account_id, "credit": -diff, "description": desc}]
        e = ledger.create_and_post(db, company.id, date_=count.date, description=desc, journal_type="cash", currency_code=vault.currency_code,
                                   branch_id=vault.branch_id, origin="vault", origin_model="VaultCount", origin_id=count.id,
                                   is_demo=count.is_demo, user_id=user_id, company_currency=company.currency_code, lines=lines)
        count.entry_id = e.id
    count.state, count.approved_by = "approved", user_id
    db.flush()
    audit.log(db, "approve", "VaultCount", count.id,
              f"Arqueo bóveda {vault.name}: contado {D(count.counted):,.2f}, libros {D(count.book_balance):,.2f}, diferencia {diff:,.2f}",
              company_id=company.id)
    return count


def vault_summary(db: Session, v: Vault) -> dict:
    bal = book_balance(db, v)
    last = db.scalar(select(VaultCount).where(VaultCount.vault_id == v.id, VaultCount.state == "approved").order_by(VaultCount.date.desc(), VaultCount.id.desc()).limit(1))
    ins = db.scalar(select(func.coalesce(func.sum(VaultMovement.amount), 0)).where(VaultMovement.vault_id == v.id, VaultMovement.counterpart == "custody",
                                                                                 VaultMovement.direction == "in"))
    outs = db.scalar(select(func.coalesce(func.sum(VaultMovement.amount), 0)).where(VaultMovement.vault_id == v.id, VaultMovement.counterpart == "custody",
                                                                                  VaultMovement.direction == "out"))
    custody = money(D(ins) - D(outs))
    return {"balance": bal, "custody_balance": custody, "own_balance": money(bal - custody),
            "over_limit": bool(D(v.max_amount)) and bal > D(v.max_amount),
            "last_count_date": last.date if last else None, "last_count_difference": last.difference if last else None,
            "days_since_count": (date.today() - last.date).days if last else None,
            "account_code": v.account.code, "account_name": v.account.name}
