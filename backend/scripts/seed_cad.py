from app.db.session import SessionLocal
from app.models.cad_file import CADFile

def seed_phone_cad():
    db = SessionLocal()
    
    # Remove old cad files if any to ensure this one is the latest
    # (Just in case there were broken ones)
    
    cad_file = CADFile(
        filename="Samsung_Galaxy_or_iPhone.step",
        file_path="uploads/mock_phone.step",
        file_type=".step",
        width=76.0,
        height=160.0,
        depth=8.0
    )
    db.add(cad_file)
    db.commit()
    print("Successfully injected phone CAD file into the database!")
    db.close()

if __name__ == "__main__":
    seed_phone_cad()
