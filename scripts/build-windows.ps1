param([switch]$CheckVoice)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if (-not $env:CARGO_TARGET_DIR) {
    $env:CARGO_TARGET_DIR = Join-Path $env:TEMP "myme-cargo-target"
}
$env:CARGO_PROFILE_RELEASE_OPT_LEVEL = "1"
& cargo test --locked --manifest-path (Join-Path $Root "Cargo.toml")
if ($LASTEXITCODE -ne 0) { throw "Tests failed" }
& cargo build --locked --release --manifest-path (Join-Path $Root "Cargo.toml")
if ($LASTEXITCODE -ne 0) { throw "Build failed" }
$Destination = Join-Path $Root "bin/windows"
New-Item -ItemType Directory -Force -Path $Destination | Out-Null
Copy-Item (Join-Path $env:CARGO_TARGET_DIR "release/myme.exe") (Join-Path $Destination "myme.exe") -Force

Copy-Item (Join-Path $env:CARGO_TARGET_DIR "release/myme-engine.exe") (Join-Path $Destination "myme-engine.exe") -Force

if ($CheckVoice) {
    # MyMe is a GUI executable. Wait for its exit code without a console.
    $Process = Start-Process -FilePath (Join-Path $Destination "myme-engine.exe") -ArgumentList "--check-voice" -Wait -PassThru
    if ($Process.ExitCode -ne 0) { throw "Voice pipeline check failed (exit $($Process.ExitCode))" }
    Write-Host "Voice pipeline check passed"
}
