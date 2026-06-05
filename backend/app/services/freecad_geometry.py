import subprocess
import json
import tempfile
import os
import platform

def get_freecad_cmd():
    if "FREECAD_CMD" in os.environ:
        return os.environ["FREECAD_CMD"]
    
    sys_name = platform.system()
    if sys_name == "Windows":
        return r"C:\Program Files\FreeCAD 1.1\bin\FreeCADCmd.exe"
    elif sys_name == "Darwin":
        mac_paths = [
            "/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd",
            "/Applications/FreeCAD.app/Contents/MacOS/FreeCADCmd"
        ]
        for p in mac_paths:
            if os.path.exists(p):
                return p
        return "FreeCADCmd"
    else:
        return "FreeCADCmd"

FREECAD_CMD = get_freecad_cmd()


def extract_iges_geometry(file_path: str):

    geometry_data = {
        "file_path": file_path
    }

    try:

        temp_script = f'''
import Part
import json

shape = Part.Shape()

shape.read(r"{file_path}")

bbox = shape.BoundBox

data = {{
    "faces_count": len(shape.Faces),
    "edges_count": len(shape.Edges),
    "vertices_count": len(shape.Vertexes),
    "solids_count": len(shape.Solids),
    "width": bbox.XLength,
    "height": bbox.YLength,
    "depth": bbox.ZLength
}}

print(json.dumps(data))
'''

        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=".py",
            mode="w"
        ) as script_file:

            script_file.write(temp_script)

            script_path = script_file.name

        result = subprocess.run(
            [FREECAD_CMD, script_path],
            capture_output=True,
            text=True
        )

        output_lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        
        json_output = None
        for line in reversed(output_lines):
            if line.startswith('{') and line.endswith('}'):
                json_output = line
                break
                
        if json_output:
            geometry_data.update(json.loads(json_output))
        else:
            raise RuntimeError(f"Could not find JSON in FreeCAD output: {result.stdout}")

    except Exception as e:

        geometry_data.update({
            "error": str(e)
        })

    return geometry_data

def export_cad_to_stl(file_path: str, output_path: str):
    """
    Export IGES/STEP to STL using FreeCAD headless mode.
    """
    temp_script = f'''
import Part
import Mesh

try:
    shape = Part.Shape()
    shape.read(r"{file_path}")
    mesh = Mesh.Mesh()
    mesh.addFacets(shape.tessellate(0.1))
    mesh.write(r"{output_path}")
    print("EXPORT_SUCCESS")
except Exception as e:
    print(f"EXPORT_FAILED: {{str(e)}}")
'''
    with tempfile.NamedTemporaryFile(delete=False, suffix=".py", mode="w") as script_file:
        script_file.write(temp_script)
        script_path = script_file.name

    try:
        result = subprocess.run([FREECAD_CMD, script_path], capture_output=True, text=True)
        import os
        if os.path.exists(script_path):
            os.remove(script_path)
            
        if "EXPORT_SUCCESS" not in result.stdout:
            raise Exception(f"FreeCAD failed to export STL: {result.stdout} {result.stderr}")
            
    except Exception as e:
        raise Exception(f"Error executing FreeCAD: {e}")
        
    return output_path