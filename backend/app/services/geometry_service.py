from pathlib import Path
import trimesh

from app.services.freecad_geometry import extract_iges_geometry
from app.services.cad_metrology import load_cad_profile


def extract_geometry(file_path: str):

    file_extension = Path(file_path).suffix.lower()

    geometry_data = {
        "file_path": file_path,
        "file_type": file_extension,
    }

    try:

        if file_extension == ".stl":

            mesh = trimesh.load_mesh(file_path)

            bounding_box = mesh.bounding_box.extents

            geometry_data.update({
                "vertices_count": len(mesh.vertices),
                "faces_count": len(mesh.faces),
                "width": float(bounding_box[0]),
                "height": float(bounding_box[1]),
                "depth": float(bounding_box[2]),
            })

        elif file_extension == ".dxf":

            profile = load_cad_profile(file_path)

            geometry_data.update({
                "width": profile.width_mm,
                "height": profile.height_mm,
                "depth": profile.depth_mm,
                "edges_count": len(profile.polylines),
                "holes_count": len(profile.circles),
                "metrology_note": "DXF loaded as 2D top-view reference.",
            })

        elif file_extension in [".iges", ".igs", ".step", ".stp"]:

            geometry_data.update(
                extract_iges_geometry(file_path)
            )

        else:

            geometry_data.update({
                "error": "Unsupported geometry format"
            })

    except Exception as e:

        geometry_data.update({
            "error": str(e)
        })

    return geometry_data
