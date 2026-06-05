import cv2
import random
import numpy as np

from pathlib import Path


OUTPUT_DIR = Path("synthetic_data/images")

OUTPUT_DIR.mkdir(
    parents=True,
    exist_ok=True
)


DEFECT_OUTPUT_DIR = Path(
    "synthetic_data/defects"
)

DEFECT_OUTPUT_DIR.mkdir(
    parents=True,
    exist_ok=True
)


def render_mesh_to_image(mesh, view):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=(6.4, 4.8), dpi=100) # 640x480
    ax = fig.add_subplot(111, projection='3d')
    
    vertices = mesh.vertices
    faces = mesh.faces
    
    # Scale and center
    center = mesh.bounding_box.centroid
    scale = mesh.bounding_box.extents.max()
    vertices = (vertices - center) / scale
    
    ax.plot_trisurf(vertices[:, 0], vertices[:, 1], vertices[:, 2], triangles=faces, color='lightgray', shade=True)
    
    if view == 'front':
        ax.view_init(elev=0, azim=-90)
    elif view == 'top':
        ax.view_init(elev=90, azim=-90)
    elif view == 'right':
        ax.view_init(elev=0, azim=0)
    elif view == 'isometric':
        ax.view_init(elev=30, azim=-45)
        
    # Prevent the CAD model from getting chopped off by forcing the cubic bounds
    ax.set_xlim([-0.6, 0.6])
    ax.set_ylim([-0.6, 0.6])
    ax.set_zlim([-0.6, 0.6])
        
    ax.set_box_aspect([1, 1, 1])
    ax.axis('off')
    
    fig.canvas.draw()
    # Convert RGBA buffer to BGR for cv2
    image = np.asarray(fig.canvas.buffer_rgba())
    image = cv2.cvtColor(image, cv2.COLOR_RGBA2BGR)
    plt.close(fig)
    return image

def generate_multi_view_renders(file_path: str):
    import trimesh
    from app.services.freecad_geometry import export_cad_to_stl
    import os

    generated_images = []
    base_name = Path(file_path).stem
    
    ext = Path(file_path).suffix.lower()
    mesh = None
    
    # Try to load or convert mesh
    try:
        if ext in ['.iges', '.igs', '.step', '.stp']:
            temp_stl = str(Path(file_path).parent / f"{base_name}_temp.stl")
            export_cad_to_stl(file_path, temp_stl)
            mesh = trimesh.load_mesh(temp_stl)
            if os.path.exists(temp_stl):
                os.remove(temp_stl)
        elif ext == '.stl':
            mesh = trimesh.load_mesh(file_path)
    except Exception as e:
        print(f"Failed to load CAD mesh: {e}. Falling back to mock images.")
        mesh = None

    views = ["front", "top", "right", "isometric"]

    # Handle if trimesh returned a Scene instead of a single Trimesh
    if mesh is not None and hasattr(mesh, 'dump'):
        try:
            mesh = mesh.dump(concatenate=True)
        except Exception as e:
            print(f"Failed to dump mesh scene: {e}")
            mesh = None

    for view in views:
        image = None
        if mesh is not None and not getattr(mesh, 'is_empty', False):
            try:
                image = render_mesh_to_image(mesh, view)
            except Exception as e:
                print(f"Error rendering mesh for {view}: {e}")
                image = None
        
        if image is None:
            # Fallback to mock image if mesh rendering failed or mesh is empty
            image = 255 * np.ones((480, 640, 3), dtype=np.uint8)
            cv2.putText(image, f"{base_name} - {view}", (50, 240), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 2)

        output_path = OUTPUT_DIR / f"{base_name}_{view}.png"
        if not cv2.imwrite(str(output_path), image):
            raise RuntimeError(f"Could not write synthetic render: {output_path}")
        generated_images.append(str(output_path))

    return {
        "generated_views": generated_images
    }


def add_synthetic_defects(image_path: str):

    image = cv2.imread(image_path)

    height, width = image.shape[:2]

    defect_labels = []

    number_of_defects = random.randint(1, 5)

    for _ in range(number_of_defects):

        defect_type = random.choice([
            "scratch",
            "hole",
            "crack",
            "dent"
        ])

        x1 = random.randint(20, width - 100)
        y1 = random.randint(20, height - 100)

        w = random.randint(30, 120)
        h = random.randint(20, 100)

        x2 = x1 + w
        y2 = y1 + h

        color = (0, 0, 255)

        if defect_type == "scratch":

            cv2.line(
                image,
                (x1, y1),
                (x2, y2),
                color,
                thickness=random.randint(2, 5)
            )

        elif defect_type == "hole":

            cv2.circle(
                image,
                (x1, y1),
                random.randint(10, 40),
                color,
                -1
            )

        elif defect_type == "crack":

            points = []

            for i in range(5):

                points.append((
                    x1 + random.randint(-20, 20),
                    y1 + i * 20
                ))

            for i in range(len(points) - 1):

                cv2.line(
                    image,
                    points[i],
                    points[i + 1],
                    color,
                    2
                )

        elif defect_type == "dent":

            cv2.ellipse(
                image,
                (x1, y1),
                (w // 4, h // 4),
                0,
                0,
                360,
                (50, 50, 50),
                -1
            )

        defect_labels.append(
            (x1, y1, x2, y2)
        )

    output_path = (
        DEFECT_OUTPUT_DIR /
        (
            Path(image_path).stem
            + "_defect.png"
        )
    )

    if not cv2.imwrite(str(output_path), image):
        raise RuntimeError(f"Could not write synthetic defect image: {output_path}")

    return str(output_path), defect_labels
