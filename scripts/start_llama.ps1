param(
    [string]$ServerPath,
    [string]$ModelPath,
    [string]$Device = 'Vulkan0',
    [ValidateRange(1024, 65535)][int]$Port = 8080
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not $ServerPath) {
    $ServerPath = Join-Path $root '.tooling/llama-b12758-vulkan/llama-server.exe'
}
if (-not $ModelPath) {
    $ModelPath = Join-Path $root 'models/Qwen3-4B-Q4_K_M.gguf'
}
$binary = Get-Item -LiteralPath $ServerPath
$model = Get-Item -LiteralPath $ModelPath
$logs = Join-Path $root 'runs/llama-server'
New-Item -Path $logs -ItemType Directory -Force | Out-Null
$launchArgs = @(
    '--model', ('"' + $model.FullName + '"'),
    '--alias', 'Qwen3-4B-Q4_K_M',
    '--ctx-size', '16384',
    '--parallel', '1',
    '--device', $Device,
    '--gpu-layers', 'auto',
    '--reasoning', 'off',
    '--host', '127.0.0.1',
    '--port', $Port
)
$server = Start-Process -FilePath $binary.FullName -WorkingDirectory $binary.DirectoryName -ArgumentList $launchArgs `
    -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logs 'stdout.log') `
    -RedirectStandardError (Join-Path $logs 'stderr.log') -PassThru
[pscustomobject]@{ Pid = $server.Id; Health = "http://127.0.0.1:${Port}/health"; Logs = $logs }
