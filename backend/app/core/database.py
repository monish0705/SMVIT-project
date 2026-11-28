from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker
from app.core.config import settings

database_url = settings.DATABASE_URL
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql+psycopg2://", 1)
elif database_url.startswith("postgresql://"):
    database_url = database_url.replace("postgresql://", "postgresql+psycopg2://", 1)

# If SQLite, ensure foreign keys and thread safety
connect_args = {}
if database_url.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(
    database_url,
    connect_args=connect_args,
    pool_pre_ping=True,
    echo=False,
    future=True
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def ensure_schema_columns():
    """Safely add newly introduced columns on existing SQLite/PostgreSQL databases."""
    alter_stmts = [
        ("incidents", "is_repeat_failure", "BOOLEAN DEFAULT 0" if database_url.startswith("sqlite") else "BOOLEAN DEFAULT FALSE"),
        ("incidents", "previous_incident_id", "VARCHAR(36)"),
        ("incidents", "repair_cost_estimate", "JSON"),
        ("evidence_assets", "inline_thumbnail_b64", "TEXT"),
        ("evidence_assets", "inline_annotated_b64", "TEXT"),
    ]
    with engine.begin() as conn:
        for table, col, ddl in alter_stmts:
            try:
                if database_url.startswith("sqlite"):
                    rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
                    existing = {r[1] for r in rows}
                else:
                    rows = conn.execute(
                        text("SELECT column_name FROM information_schema.columns WHERE table_name = :t"),
                        {"t": table},
                    ).fetchall()
                    existing = {r[0] for r in rows}
                if existing and col not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))
            except Exception:
                pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

