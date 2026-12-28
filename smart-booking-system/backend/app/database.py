from collections.abc import Generator

from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings


def build_engine(database_url: str = settings.database_url) -> Engine:
    if not database_url.startswith("mysql+pymysql://"):
        raise ValueError("DATABASE_URL must use the MySQL PyMySQL driver.")
    return create_engine(
        database_url,
        pool_pre_ping=True,
    )


engine = build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def initialize_database(bind: Engine = engine) -> None:
    from app.models import Base

    Base.metadata.create_all(bind=bind)
    account_columns = {
        column["name"] for column in inspect(bind).get_columns("customer_accounts")
    }
    if "phone" not in account_columns:
        with bind.begin() as connection:
            connection.execute(
                text("ALTER TABLE customer_accounts ADD COLUMN phone VARCHAR(40) NULL")
            )


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
