[CmdletBinding()]
param(
    [string]$LlamaServerPath,
    [string]$ModelDirectory = (Join-Path (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent) '.local\ai05-vision-model'),
    [ValidateRange(1, 65535)][int]$Port = 9932,
    [ValidateRange(0, 99)][int]$GpuLayers = 99
)

$ErrorActionPreference = 'Stop'
$backend = Split-Path $PSScriptRoot -Parent
$project = Split-Path $backend -Parent
$python = Join-Path $backend '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Cần tạo môi trường Python của backend và cài các gói phụ thuộc trước khi khởi động mô hình.'
}
if (-not $LlamaServerPath) {
    $installed = Get-Command 'llama-server.exe' -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($installed) {
        $LlamaServerPath = $installed.Source
    } else {
        $running = Get-Process -Name 'llama-server' -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($running) { $LlamaServerPath = $running.Path }
    }
}
if (-not $LlamaServerPath -or -not (Test-Path -LiteralPath $LlamaServerPath -PathType Leaf)) {
    throw 'Cần truyền -LlamaServerPath trỏ tới llama-server.exe.'
}

$model = Join-Path $ModelDirectory 'Qwen2-VL-2B-Instruct-Q4_K_M.gguf'
$projector = Join-Path $ModelDirectory 'mmproj-Qwen2-VL-2B-Instruct-Q8_0.gguf'
if (-not (Test-Path -LiteralPath $model -PathType Leaf) -or
    -not (Test-Path -LiteralPath $projector -PathType Leaf)) {
    throw "Cần đủ hai tệp mô hình Qwen nhận ảnh trong $ModelDirectory."
}

$listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $Port)
try {
    $listener.Start()
} catch [Net.Sockets.SocketException] {
    throw "Không thể mở cổng $Port trên máy này. Kiểm tra tiến trình đang dùng cổng hoặc chọn cổng khác."
} finally {
    $listener.Stop()
}

$logs = Join-Path $project '.local\ai-vision-runtime'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$errorLog = Join-Path $logs "vision-$Port.stderr.log"
$arguments = @('-m', ('"{0}"' -f (Resolve-Path -LiteralPath $model).Path),
    '--mmproj', ('"{0}"' -f (Resolve-Path -LiteralPath $projector).Path),
    '--host', '127.0.0.1', '--port', "$Port", '--alias', 'greencity-vision', '-c', '4096', '-np', '1', '-ngl', "$GpuLayers")
$server = Start-Process -FilePath $LlamaServerPath -ArgumentList $arguments -WindowStyle Hidden -PassThru `
    -RedirectStandardError $errorLog -RedirectStandardOutput (Join-Path $logs "vision-$Port.stdout.log")

try {
    Write-Host "Đang khởi động máy chủ nhận ảnh trên cổng $Port."
    $health = "http://127.0.0.1:$Port/health"
    $startup = [Diagnostics.Stopwatch]::StartNew()
    $ready = $false
    while ($startup.Elapsed.TotalSeconds -lt 90) {
        if ($server.HasExited) { throw "Máy chủ nhận ảnh đã dừng. Nhật ký: $errorLog" }
        try {
            $ready = (Invoke-WebRequest -Uri $health -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200
        } catch {
            Start-Sleep -Milliseconds 500
        }
        if ($ready) { break }
    }
    if (-not $ready) { throw "Máy chủ nhận ảnh chưa phản hồi. Nhật ký: $errorLog" }

    Write-Host 'Đang làm nóng mô hình bằng tem giả lập.'
    Push-Location -LiteralPath $backend
    try {
        & $python -m scripts.warm_vision --port $Port
        if ($LASTEXITCODE -ne 0) { throw "Mô hình chưa đọc được tem giả lập. Nhật ký: $errorLog" }
    } finally {
        Pop-Location
    }

    Write-Host "Máy chủ nhận ảnh đã sẵn sàng trên cổng $Port. Nhấn Ctrl+C để dừng."
    while (-not $server.WaitForExit(500)) { }
    if ($server.ExitCode -ne 0) { throw "Máy chủ nhận ảnh đã dừng. Nhật ký: $errorLog" }
} finally {
    if (-not $server.HasExited) { Stop-Process -InputObject $server }
    $server.Dispose()
}
