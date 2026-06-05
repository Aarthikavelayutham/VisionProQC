from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import app.models.all_models as models

engine = create_engine("postgresql+psycopg2://postgres:Abinaya%402005@localhost:5432/industrial_ai_db")
Session = sessionmaker(bind=engine)
session = Session()

ms = session.query(models.ModelDB).all()
print("Models:")
for m in ms:
    print(m.id, m.name, m.path, m.is_active)
session.close()
