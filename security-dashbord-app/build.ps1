# Configuration
$CONTAINER_NAME = "pdf-security-dashboard"
$IMAGE_NAME = "pdf-security-dashboard"
$TAR_FILE = "pdf-security-dashboard.tar"
$COMPRESSED_FILE = "pdf-security-dashboard.tar.gz"

Write-Host "==========================================" -ForegroundColor Cyan
Write-Host " Starting CI/CD Pipeline for PDF Security Dashboard " -ForegroundColor Cyan
Write-Host "==========================================" -ForegroundColor Cyan

# 1. Clean old artifacts
Write-Host "[1/6] Cleaning old artifacts..." -ForegroundColor Yellow
if (Test-Path $TAR_FILE) { Remove-Item $TAR_FILE -Force }
if (Test-Path $COMPRESSED_FILE) { Remove-Item $COMPRESSED_FILE -Force }

# 2. Stop and remove old container
Write-Host "[2/6] Stopping and removing old container ($CONTAINER_NAME)..." -ForegroundColor Yellow
docker stop $CONTAINER_NAME 2>$null
docker rm $CONTAINER_NAME 2>$null

# 3. Remove old image
Write-Host "[3/6] Removing old Docker image ($IMAGE_NAME)..." -ForegroundColor Yellow
docker rmi $IMAGE_NAME 2>$null

# 4. Build new image (multi-stage)
Write-Host "[4/6] Building new Docker image ($IMAGE_NAME)..." -ForegroundColor Yellow
docker build -t $IMAGE_NAME .
if (-not $?) {
    Write-Host "Build failed!" -ForegroundColor Red
    exit 1
}

# 5. Save image to tar
Write-Host "[5/6] Saving image to $TAR_FILE..." -ForegroundColor Yellow
docker save -o $TAR_FILE $IMAGE_NAME

# 6. Compress with gzip
Write-Host "[6/6] Compressing to $COMPRESSED_FILE..." -ForegroundColor Yellow
tar -czf $COMPRESSED_FILE $TAR_FILE
Remove-Item $TAR_FILE -Force

$size = (Get-Item $COMPRESSED_FILE).Length / 1MB
$sizeFormatted = "{0:N1} MB" -f $size

Write-Host "==========================================" -ForegroundColor Green
Write-Host " Pipeline completed successfully!" -ForegroundColor Green
Write-Host " Compressed image: $COMPRESSED_FILE ($sizeFormatted)" -ForegroundColor Green
Write-Host "==========================================" -ForegroundColor Green
