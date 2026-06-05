# VisionproQC - Jetson Orin Nano Deployment Guide

Deploying VisionproQC on a Jetson Orin Nano requires specialized PyTorch versions provided by NVIDIA and optimizing the YOLO model using TensorRT to achieve real-time inference speeds.

We have provided a unified `deploy_jetson.sh` script to automate this process. This script uses a **Python Virtual Environment (`venv`)** to ensure system packages do not conflict, which is best practice.

## Prerequisites

1. **Check your JetPack Version**: 
   The Jetson Orin Nano is usually flashed with JetPack 5 (Ubuntu 20.04) or JetPack 6 (Ubuntu 22.04). You need to know which one you are running.
   ```bash
   # Check JetPack version
   cat /etc/nv_tegra_release
   # Or check Ubuntu version
   lsb_release -a
   ```
   * Ubuntu 20.04 = JetPack 5 (`jp5`)
   * Ubuntu 22.04 = JetPack 6 (`jp6`)

## Deployment Steps

### 1. Run the Deployment Script

Run the automated script and pass your JetPack version (`jp5` or `jp6`) as an argument. The script will automatically create a virtual environment, install dependencies, and convert the AI model to a fast TensorRT `.engine` file.

**For JetPack 6 (Ubuntu 22.04, Python 3.10):**
```bash
bash deploy_jetson.sh jp6
```

**For JetPack 5 (Ubuntu 20.04, Python 3.8):**
```bash
bash deploy_jetson.sh jp5
```

> [!NOTE]  
> The script will automatically create a virtual environment named `jetson_venv` in your `backend/` directory.

### 2. Start the Backend (API & Inference)

Because the dependencies are installed in a virtual environment, you must activate it before running the backend.

Open a terminal on your Jetson:
```bash
cd backend
# Activate the virtual environment
source jetson_venv/bin/activate
# Start the FastAPI server
python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### 3. Start the Frontend (React UI)

Open a **second terminal** on your Jetson:
```bash
cd frontend
# Start the React app
npm start
```

## What the Script Does (Under the Hood)
1. **System Dependencies**: Installs required Linux packages (`libjpeg-dev`, `libopenblas-dev`, `python3-venv`, etc.).
2. **Virtual Environment**: Creates an isolated Python environment (`jetson_venv`) to prevent conflicts with the OS Python packages.
3. **NVIDIA PyTorch**: Downloads and installs the hardware-accelerated PyTorch `.whl` specifically compiled by NVIDIA for your JetPack version.
4. **Torchvision**: Compiles `torchvision` from source (this takes time but is required on Jetson).
5. **TensorRT Optimization**: Uses Ultralytics to export the base `yolo11n.pt` model to `yolo11n.engine`. The VisionproQC inference service will automatically prioritize this `.engine` file for maximum FPS.
