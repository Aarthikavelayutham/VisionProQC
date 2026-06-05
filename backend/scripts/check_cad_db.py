from app.db.session import SessionLocal
from app.models.cad_file import CADFile

db = SessionLocal()
cads = db.query(CADFile).order_by(CADFile.created_at.desc()).all()

print(f"Total CAD files in DB: {len(cads)}")
for c in cads:
    print(f"  ID={c.id} | {c.filename} | W={c.width} H={c.height} D={c.depth} | path={c.file_path}")
db.close()
