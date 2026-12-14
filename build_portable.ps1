$ErrorActionPreference = 'Stop'

$projectRoot = $PSScriptRoot
$pythonExe = Join-Path $projectRoot '.venv\Scripts\python.exe'
$portable = Join-Path $projectRoot 'dist\TimeFlow'
$expectedExe = Join-Path $portable 'TimeFlow.exe'
$stagingRoot = Join-Path $projectRoot 'build\portable-staging'
$stagedPortable = Join-Path $stagingRoot 'TimeFlow'
$workRoot = Join-Path $projectRoot 'build\portable-work'
$stagedExe = Join-Path $stagedPortable 'TimeFlow.exe'

if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
    Write-Error "Portable build was not started: virtual-environment interpreter not found at '$pythonExe'. Create .venv and install dependencies from requirements.txt."
    exit 1
}

try {
    Push-Location $projectRoot
    try {
        & $pythonExe -m PyInstaller --clean --noconfirm --distpath $stagingRoot --workpath $workRoot TimeFlow.spec
        $pyinstallerExitCode = $LASTEXITCODE
    }
    finally {
        Pop-Location
    }

    if ($pyinstallerExitCode -ne 0) {
        throw "PyInstaller завершился с кодом $pyinstallerExitCode."
    }

    if (-not (Test-Path -LiteralPath $stagedExe -PathType Leaf)) {
        throw "PyInstaller завершился без ошибки, но EXE не найден по ожидаемому пути '$stagedExe'."
    }

    New-Item -ItemType Directory -Force -Path (Join-Path $stagedPortable 'data') | Out-Null
    Copy-Item -LiteralPath (Join-Path $projectRoot 'README.txt') -Destination (Join-Path $stagedPortable 'README.txt') -Force

    # Merge the freshly built application into dist without deleting the
    # existing data directory or its user's SQLite database.
    New-Item -ItemType Directory -Force -Path $portable | Out-Null
    Copy-Item -Path (Join-Path $stagedPortable '*') -Destination $portable -Recurse -Force

    if (-not (Test-Path -LiteralPath $expectedExe -PathType Leaf)) {
        throw "Portable EXE was not installed at the expected path '$expectedExe'."
    }

    Write-Host "Portable build prepared: $portable"
    Write-Host "Executable: $expectedExe"
}
catch {
    Write-Error "Portable build failed: $($_.Exception.Message)"
    exit 1
}

