from sqlalchemy import select
from sqlalchemy.orm import Session
from .models import JournalEntry, JournalLine, LedgerAccount

class LedgerError(ValueError): pass

def post_entry(db: Session, *, reference: str, source: str, source_id: str, description: str, lines: list[dict]):
    if len(lines) < 2: raise LedgerError("A journal entry needs at least two lines")
    if db.scalar(select(JournalEntry.id).where(JournalEntry.reference == reference)):
        raise LedgerError("Journal reference already exists")
    debit=sum(int(x.get("debit",0)) for x in lines)
    credit=sum(int(x.get("credit",0)) for x in lines)
    if debit <= 0 or debit != credit: raise LedgerError("Journal entry is not balanced")
    accounts={a.id:a for a in db.scalars(select(LedgerAccount).where(LedgerAccount.id.in_([x["account_id"] for x in lines])))}
    if len(accounts) != len({x["account_id"] for x in lines}): raise LedgerError("Unknown ledger account")
    for line in lines:
        d=int(line.get("debit",0)); c=int(line.get("credit",0))
        if d < 0 or c < 0 or (d and c): raise LedgerError("Each line must contain a non-negative debit or credit, not both")
    entry=JournalEntry(reference=reference,source=source,source_id=source_id,description=description)
    entry.lines=[JournalLine(account_id=x["account_id"],debit=int(x.get("debit",0)),credit=int(x.get("credit",0)),memo=x.get("memo","")) for x in lines]
    db.add(entry); db.flush()
    return entry
