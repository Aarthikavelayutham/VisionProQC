#!/bin/bash

echo "==========================================================="
echo "   VisionproQC - Jetson Deployment Automation Script"
echo "==========================================================="

# Exit immediately if a command exits with a non-zero status
set -e

# Default to jp6 if not specified
JP_VERSION=${1:-jp6}

echo "Target JetPack Version: $JP_VERSION"

echo "[1/5] Updating system and installing system dependencies..."
sudo apt-get update
sudo apt-get install -y python3-pip python3-dev python3-venv libopenblas-dev libopenmpi-dev curl git wget ca-certificates
sudo apt-get install -y libjpeg-dev zlib1g-dev libpython3-dev libavcodec-dev libavformat-dev libswscale-dev

if ! command -v node >/dev/null 2>&1 || [ "$(node -v | sed 's/v//' | cut -d. -f1)" -lt 18 ]; then
    echo "Installing Node.js 20 for the Vite frontend..."
    curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
    sudo apt-get install -y nodejs
else
    echo "Node.js $(node -v) detected."
fi

echo "[2/5] Setting up Python Virtual Environment (Backend)..."
cd backend

# Create virtual environment if it doesn't exist
if [ ! -d "jetson_venv" ]; then
    python3 -m venv jetson_venv
    echo "Virtual environment 'jetson_venv' created."
fi

# Activate virtual environment
source jetson_venv/bin/activate
echo "Virtual environment activated."

python3 -m pip install --upgrade pip

# Install FastAPI and general dependencies (excluding PyTorch/Ultralytics)
if [ -f "data/requirements.txt" ]; then
    grep -v -e "torch" -e "torchvision" -e "ultralytics" data/requirements.txt > requirements_jetson.txt
    pip3 install -r requirements_jetson.txt
else
    echo "Warning: data/requirements.txt not found! Trying root requirements.txt..."
    if [ -f "requirements.txt" ]; then
        grep -v -e "torch" -e "torchvision" -e "ultralytics" requirements.txt > requirements_jetson.txt
        pip3 install -r requirements_jetson.txt
    else
        echo "Error: requirements.txt not found!"
        exit 1
    fi
fi

# Jetson specific PyTorch installation (Required for hardware acceleration)
echo "Installing NVIDIA optimized PyTorch for Jetson..."
if [ "$JP_VERSION" == "jp5" ]; then
    # JetPack 5.1 (Python 3.8)
    WHEEL_URL="https://developer.download.nvidia.com/compute/redist/jp/v512/pytorch/torch-2.1.0a0+41361538.nv23.06-cp38-cp38-linux_aarch64.whl"
    TORCHVISION_VERSION="v0.16.0"
elif [ "$JP_VERSION" == "jp6" ]; then
    # JetPack 6.0 (Python 3.10)
    WHEEL_URL="https://developer.download.nvidia.com/compute/redist/jp/v60/pytorch/torch-2.3.0a0+ebedce2.nv24.04-cp310-cp310-linux_aarch64.whl"
    TORCHVISION_VERSION="v0.18.0"
else
    echo "Error: Unknown JetPack version. Use 'jp5' or 'jp6'."
    exit 1
fi

wget $WHEEL_URL -O torch.whl
pip3 install torch.whl
rm torch.whl

# Install Torchvision for Jetson from source
echo "Installing Torchvision..."
sudo apt-get install -y libjpeg-dev zlib1g-dev
if [ -d "torchvision" ]; then
    rm -rf torchvision
fi
git clone --branch "$TORCHVISION_VERSION" https://github.com/pytorch/vision torchvision
cd torchvision
python3 setup.py install
cd ..
rm -rf torchvision

# Install Ultralytics (YOLO) which natively supports TensorRT on Jetson
pip3 install ultralytics

echo "[3/5] Setting up React Frontend..."
cd ../frontend
npm install

echo "[4/5] Optimizing YOLO Model to TensorRT for Jetson Performance..."
cd ../backend
echo "This will take a few minutes as TensorRT optimizes the AI for this specific Jetson GPU."
# We use yolo export to convert the .pt file to an .engine file for maximum FPS
yolo export model=yolo11n.pt format=engine workspace=4
# Note: If you have a custom best.pt, run: yolo export model=runs/detect/train/weights/best.pt format=engine

echo "[5/5] Deployment Complete!"
echo "-----------------------------------------------------------"
echo "To start the system on your Jetson:"
echo "1. Open a terminal and run the backend inside the virtual environment:"
echo "   cd backend"
echo "   source jetson_venv/bin/activate"
echo "   python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000"
echo "2. Open a second terminal and run the frontend:"
echo "   cd frontend && npm run dev -- --host 0.0.0.0 --port 5173"
echo "-----------------------------------------------------------"
echo "Your AI inspection system will now run exactly as it did on your Mac, but utilizing the Jetson GPU for real-time FPS!"
