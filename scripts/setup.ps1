param(
  [string]$Python = 'python',
  [switch]$SkipModels,
  [string]$Models = 'all'
)

$ErrorActionPreference = 'Stop'
$requirements = Join-Path $PSScriptRoot '..\requirements.txt'
Write-Host "Installing Skydive voice dependencies with $Python ..."
& $Python -m pip install --disable-pip-version-check -r $requirements
if ($LASTEXITCODE -ne 0) {
  throw "pip install failed with exit code $LASTEXITCODE"
}
if (-not $SkipModels) {
  Write-Host 'Downloading X-ASR speech models (about 490 MiB; existing files are skipped) ...'
  $downloader = Join-Path $PSScriptRoot 'download_model.py'
  & $Python $downloader --models $Models
  if ($LASTEXITCODE -ne 0) {
    throw "model download failed with exit code $LASTEXITCODE"
  }
  Write-Host 'Dependencies and models installed. Start the service from the Voice control page in DSH.'
} else {
  Write-Host 'Dependencies installed (models skipped). Start the service from the Voice control page in DSH.'
}
