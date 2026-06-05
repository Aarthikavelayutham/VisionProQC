from sqlalchemy import create_engine, text
engine = create_engine("postgresql+psycopg2://postgres:Abinaya%402005@localhost:5432/industrial_ai_db")
with engine.connect() as conn:
    try:
        conn.execute(text("ALTER TABLE cad_files ADD COLUMN width FLOAT;"))
        conn.execute(text("ALTER TABLE cad_files ADD COLUMN height FLOAT;"))
        conn.execute(text("ALTER TABLE cad_files ADD COLUMN depth FLOAT;"))
        conn.commit()
        print("Columns added successfully.")
    except Exception as e:
        print("Error:", e)
