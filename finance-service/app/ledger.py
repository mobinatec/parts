from sqlalchemy import select
from sqlalchemy.orm import Session
from .models import JournalEntry, JournalLine, LedgerAccount

class LedgerError(ValueError):
    pass

def post_entry(db: Session, *, reference: str, source: str, source_id: str, description: str, lines: list[dict], currency: str = "IRR", reversal_of_id: int | None = None):
    if not reference or not source or not source_id:
        raise LedgerError("Reference, source and source_id are required")
    if len(lines) < 2:
        raise LedgerError("A journal entry needs at least two lines")
    if db.scalar(select(JournalEntry.id).where(JournalEntry.reference == reference)):
        raise LedgerError("Journal reference already exists")
    debit = sum(int(x.get("debit", 0)) for x in lines)
    credit = sum(int(x.get("credit", 0)) for x in lines)
    if debit <= 0 or debit != credit:
        raise LedgerError("Journal entry is not balanced")
    account_ids = {int(x["account_id"]) for x in lines}
    accounts = {a.id: a for a in db.scalars(select(LedgerAccount).where(LedgerAccount.id.in_(account_ids)).with_for_update())}
    if len(accounts) != len(account_ids):
        raise LedgerError("Unknown ledger account")
    for line in lines:
        d, c = int(line.get("debit", 0)), int(line.get("credit", 0))
        if d < 0 or c < 0 or (d and c) or (d == 0 and c == 0):
            raise LedgerError("Each line must contain exactly one positive debit or credit")
        account = accounts[int(line["account_id"])]
        if not account.is_active:
            raise LedgerError(f"Ledger account {account.code} is inactive")
        if account.currency != currency:
            raise LedgerError("All journal accounts must use the journal currency")
    entry = JournalEntry(reference=reference, source=source, source_id=source_id, description=description, currency=currency, reversal_of_id=reversal_of_id)
    entry.lines = [JournalLine(account_id=int(x["account_id"]), debit=int(x.get("debit", 0)), credit=int(x.get("credit", 0)), memo=str(x.get("memo", ""))[:250]) for x in lines]
    db.add(entry)
    db.flush()
    return entry
