from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, declarative_base

from app.core.config import settings


engine = create_engine(settings.DATABASE_URL)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()


def run_lightweight_migrations() -> None:
    """Apply tiny additive migrations for existing local SQLite databases."""
    if not settings.DATABASE_URL.startswith("sqlite"):
        return

    expected_columns = {
        "cad_files": {
            "width": "FLOAT",
            "height": "FLOAT",
            "depth": "FLOAT",
            "is_active": "BOOLEAN DEFAULT 0",
            "model_id": "INTEGER",
            "product_model_name": "VARCHAR",
            "upload_index": "INTEGER",
            "training_status": "VARCHAR DEFAULT 'not_started'",
            "training_message": "VARCHAR",
        },
        "settings": {
            "mm_per_pixel": "FLOAT DEFAULT 0.455",
            "dimension_tolerance_mm": "FLOAT DEFAULT 1.0",
            "feature_tolerance_mm": "FLOAT DEFAULT 1.0",
            "contour_threshold": "FLOAT DEFAULT 5.0",
        }
    }

    with engine.begin() as conn:
        for table_name, columns in expected_columns.items():
            rows = conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
            if not rows:
                continue
            existing = {row[1] for row in rows}
            for column_name, column_type in columns.items():
                if column_name not in existing:
                    conn.execute(
                        text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}")
                    )

        active_count = conn.execute(
            text("SELECT COUNT(*) FROM cad_files WHERE is_active = 1")
        ).scalar()
        if active_count == 0:
            latest_id = conn.execute(
                text("SELECT id FROM cad_files ORDER BY created_at DESC, id DESC LIMIT 1")
            ).scalar()
            if latest_id is not None:
                conn.execute(text("UPDATE cad_files SET is_active = 1 WHERE id = :id"), {"id": latest_id})
