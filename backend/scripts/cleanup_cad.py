from app.db.session import SessionLocal
from app.models.cad_file import CADFile

db = SessionLocal()

# Keep only ID=22 (latest), delete 18-21 duplicates
dupes = db.query(CADFile).filter(CADFile.id.in_([18, 19, 20, 21])).all()
for d in dupes:
    db.delete(d)
db.commit()

remaining = db.query(CADFile).order_by(CADFile.created_at.desc()).all()
print(f"Final CAD files: {len(remaining)}")
for c in remaining:
    print(f"  ID={c.id} | {c.filename} | W={c.width} H={c.height} D={c.depth}")
db.close()
