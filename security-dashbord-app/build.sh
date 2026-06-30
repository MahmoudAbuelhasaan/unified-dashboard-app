#!/bin/bash

# Configuration
CONTAINER_NAME="pdf-security-dashboard"
IMAGE_NAME="pdf-security-dashboard"
TAR_FILE="pdf-security-dashboard.tar"
COMPRESSED_FILE="pdf-security-dashboard.tar.gz"

echo "=========================================="
echo " Starting CI/CD Pipeline for PDF Security Dashboard "
echo "=========================================="

# 1. Remove old saved files
echo "[1/6] Cleaning old artifacts..."
rm -f "$TAR_FILE" "$COMPRESSED_FILE" 2>/dev/null

# 2. Stop and remove old container
echo "[2/6] Stopping and removing old container ($CONTAINER_NAME)..."
sudo docker stop "$CONTAINER_NAME" 2>/dev/null
sudo docker rm "$CONTAINER_NAME" 2>/dev/null

# 3. Remove old image to force a completely clean rebuild
echo "[3/6] Removing old Docker image ($IMAGE_NAME)..."
sudo docker rmi "$IMAGE_NAME" 2>/dev/null

# 4. Build new image (multi-stage)
echo "[4/6] Building new Docker image ($IMAGE_NAME)..."
sudo docker build -t "$IMAGE_NAME" .

# 5. Save the image to tar
echo "[5/6] Saving image to $TAR_FILE..."
sudo docker save -o "$TAR_FILE" "$IMAGE_NAME"
sudo chmod 666 "$TAR_FILE"

# 6. Compress tar with gzip
echo "[6/6] Compressing to $COMPRESSED_FILE..."
gzip -9 "$TAR_FILE"
sudo chmod 666 "$COMPRESSED_FILE"

# Show size comparison
COMPRESSED_SIZE=$(du -h "$COMPRESSED_FILE" | cut -f1)

echo "=========================================="
echo "✅ Pipeline completed successfully!"
echo "Compressed image: $COMPRESSED_FILE ($COMPRESSED_SIZE)"
echo "=========================================="
