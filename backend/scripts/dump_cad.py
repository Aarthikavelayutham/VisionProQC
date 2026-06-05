import sys
import os
sys.path.append(os.path.abspath('app'))
from services.cad_metrology import load_cad_profile
profile = load_cad_profile('tests/cad_models/sprocket.step')
print("CAD Circles:")
for c in profile.circles:
    print(f"  Radius: {c.radius}, Kind: {c.kind}")
