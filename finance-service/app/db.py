from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from .config import settings

engine_options={"pool_pre_ping":True}
if settings.database_url.startswith("sqlite"):
    engine_options["connect_args"]={"check_same_thread":False}
else:
    engine_options.update(pool_size=10,max_overflow=20)

engine=create_engine(settings.database_url,**engine_options)
SessionLocal=sessionmaker(bind=engine,autoflush=False,expire_on_commit=False)

class Base(DeclarativeBase):
    pass
