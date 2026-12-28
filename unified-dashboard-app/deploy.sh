#!/bin/bash

# Configuration
CONTAINER_NAME="unified-dashboard"
IMAGE_NAME="docker.io/library/pdf-unified-dashboard:latest"
COMPRESSED_FILE="pdf-unified-dashboard.tar.gz"
TAR_FILE="pdf-unified-dashboard.tar"
HOST_PORT="5051"        # port published on the host
CONTAINER_PORT="5051"   # port uvicorn listens on inside the image (Dockerfile CMD)

echo "=========================================="
echo " Deploying PDF Unified Dashboard "
echo "=========================================="

# 1. Load image from the archive.
#    build.ps1 wraps the image tar inside a .tar.gz, so extract the inner
#    .tar first, then hand the docker-archive to podman.
if [ ! -f "$COMPRESSED_FILE" ]; then
    echo "[1/4] ❌ $COMPRESSED_FILE not found! Run build first and copy it here."
    exit 1
fi
echo "[1/4] Loading image from $COMPRESSED_FILE..."
tar -xzf "$COMPRESSED_FILE"
sudo podman load -i "$TAR_FILE"

# 2. Stop and remove old container
echo "[2/4] Stopping and removing old container ($CONTAINER_NAME)..."
sudo podman stop "$CONTAINER_NAME" 2>/dev/null
sudo podman rm "$CONTAINER_NAME" 2>/dev/null

# 3. Run new container
echo "[3/4] Starting new container ($CONTAINER_NAME) on port $HOST_PORT..."
sudo podman run -d \
    --name "$CONTAINER_NAME" \
    --restart unless-stopped \
    -e http_proxy="" -e https_proxy="" -e HTTP_PROXY="" -e HTTPS_PROXY="" \
    -e DEV_MODE=false \
    -p "$HOST_PORT:$CONTAINER_PORT" \
    "$IMAGE_NAME"

# 4. Verify
echo "[4/4] Verifying container is running..."
if sudo podman ps | grep -q "$CONTAINER_NAME"; then
    echo "=========================================="
    echo "✅ Deployment successful!"
    echo "App is running at: http://localhost:$HOST_PORT"
    echo "=========================================="
else
    echo "=========================================="
    echo "❌ Deployment failed! Check logs:"
    echo "   sudo podman logs $CONTAINER_NAME"
    echo "=========================================="
    exit 1
fi
