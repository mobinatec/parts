import asyncio
from getpass import getpass

from sqlalchemy import select

from app.db import SessionLocal, engine
from app.models import User
from app.core.security import hash_password


async def run():
    try:
        phone = input("Admin phone: ").strip()
        full_name = input("Admin full name: ").strip()
        password = getpass("Admin password (minimum 12 characters): ")
        confirm = getpass("Confirm password: ")

        if not 10 <= len(phone) <= 20:
            raise SystemExit("Invalid phone length.")
        if not 2 <= len(full_name) <= 120:
            raise SystemExit("Invalid full name.")
        if len(password) < 12:
            raise SystemExit("Password must contain at least 12 characters.")
        if password != confirm:
            raise SystemExit("Passwords do not match.")

        async with SessionLocal() as db:
            existing = await db.scalar(
                select(User).where(User.phone == phone)
            )

            if existing:
                if existing.role == "SUPER_ADMIN":
                    print("A SUPER_ADMIN with this phone already exists. No changes made.")
                    return
                raise SystemExit(
                    "This phone already belongs to another account. "
                    "No account was changed."
                )

            db.add(User(
                phone=phone,
                full_name=full_name,
                password_hash=hash_password(password),
                role="SUPER_ADMIN",
                is_active=True
            ))
            await db.commit()
            print("SUPER_ADMIN created successfully.")

    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run())
