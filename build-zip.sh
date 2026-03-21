#!/bin/bash
set -e

# =============================================================================
# Build Lambda deployment.zip
# =============================================================================

PYTHON_VERSION="3.10"

echo "==> Cleaning previous build..."
rm -rf build deployment.zip

echo "==> Creating build directory..."
mkdir build

echo "==> Installing dependencies for Linux/Python ${PYTHON_VERSION}..."
python3 -m pip install \
    --platform manylinux2014_x86_64 \
    --target build/ \
    --implementation cp \
    --python-version ${PYTHON_VERSION} \
    --only-binary=:all: \
    -r requirements.txt

echo "==> Copying source code..."
cp -r src/ build/src/

echo "==> Creating deployment.zip..."
cd build && zip -rq ../deployment.zip . && cd ..

echo "==> Done!"
echo ""
ls -lh deployment.zip
echo ""
echo "Upload deployment.zip to Lambda Console:"
echo "  1. Lambda > coordinator-middleware > Code"
echo "  2. Upload from > .zip file"
echo "  3. Select deployment.zip"
