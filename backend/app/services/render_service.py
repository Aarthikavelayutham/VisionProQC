import subprocess
import tempfile
from pathlib import Path


FREECAD_EXE = r"C:\Program Files\FreeCAD 1.1\bin\FreeCAD.exe"

RENDER_DIR = Path("renders")
RENDER_DIR.mkdir(exist_ok=True)


def render_iges_preview(file_path: str):

    output_image = RENDER_DIR / (
        Path(file_path).stem + ".png"
    )

    temp_script = f'''
import FreeCAD
import ImportGui
import FreeCADGui
import sys

doc = FreeCAD.newDocument()

ImportGui.insert(r"{file_path}", doc.Name)

FreeCADGui.activeDocument().activeView().viewIsometric()

FreeCADGui.SendMsgToActiveView("ViewFit")

FreeCADGui.activeDocument().activeView().saveImage(
    r"{output_image}",
    1200,
    900,
    "White"
)

FreeCAD.closeDocument(doc.Name)

sys.exit()

'''

    try:

        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=".py",
            mode="w"
        ) as script_file:

            script_file.write(temp_script)

            script_path = script_file.name

        process = subprocess.Popen(
            [FREECAD_EXE, script_path]
        )

        process.wait(timeout=20)

        return {
            "render_path": str(output_image),
            "status": "success"
        }

    except Exception as e:

        return {
            "error": str(e)
        }