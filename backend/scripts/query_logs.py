from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import app.models.all_models as models

engine = create_engine("postgresql+psycopg2://postgres:Abinaya%402005@localhost:5432/industrial_ai_db")
Session = sessionmaker(bind=engine)
session = Session()

logs = session.query(models.LogEntry).order_by(models.LogEntry.timestamp.desc()).limit(10).all()
print("Recent Logs:")
for l in logs:
    print(f"[{l.timestamp}] {l.level}: {l.message}")
session.close()
