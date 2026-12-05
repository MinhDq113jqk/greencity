[CmdletBinding()]
param(
    [ValidateSet('Check', 'Text', 'Vision')]
    [string]$Mode = 'Check',
    [string]$LlamaServerPath,
    [string]$TextModelPath,
    [ValidateRange(1, 65535)][int]$TextPort = 9931,
    [ValidateRange(1, 65535)][int]$VisionPort = 9932,
    [ValidateRange(0, 99)][int]$GpuLayers = 99
)

$ErrorActionPreference = 'Stop'
$backend = Split-Path $PSScriptRoot -Parent
$project = Split-Path $backend -Parent
$envFile = Join-Path $backend '.env'

$aiSwitches = @(
    'AI_TRANSLATION_ENABLED',
    'ASSISTANT_KNOWLEDGE_ENABLED',
    'ASSISTANT_COPILOT_ENABLED',
    'AI_WORKFLOW_AGENT_ENABLED',
    'AI_STATEFUL_GRAPH_ENABLED',
    'AI_CHAT_STREAMING_ENABLED',
    'AI_HYBRID_RAG_ENABLED',
    'AI_DISPATCH_ENABLED',
    'ASSISTANT_TRIAGE_ENABLED',
    'AI_MULTIMODAL_TRIAGE_ENABLED',
    'AI_PREDICTIVE_MAINT_ENABLED',
    'AI_PARCEL_OCR_ENABLED',
    'AI_DOSSIER_OCR_ENABLED',
    'AI_METER_OCR_ENABLED',
    'AI_EVIDENCE_PHOTO_CHECK_ENABLED',
    'AI_PAYMENT_MATCH_ENABLED',
    'AI_ANOMALY_ENABLED',
    'AI_EXECUTIVE_BRIEF_ENABLED',
    'AI_COMMUNITY_SUMMARY_ENABLED',
    'AI_SECURITY_HANDOFF_ENABLED',
    'ASSISTANT_ENABLED'
)

function Test-LocalModelEndpoint([int]$Port) {
    try {
        $res = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/health" -UseBasicParsing -TimeoutSec 2
        return ($res.StatusCode -eq 200)
    } catch {
        return $false
    }
}

if ($Mode -eq 'Check') {
    Write-Host '=== KIỂM TRA SẴN SÀNG HẠ TẦNG AI GREENCITY ==='
    $textUp = Test-LocalModelEndpoint -Port $TextPort
    $visionUp = Test-LocalModelEndpoint -Port $VisionPort
    Write-Host ("1. Máy chủ văn bản cục bộ (127.0.0.1:{0} · qwen3-4b):        {1}" -f $TextPort, ($(if ($textUp) { 'ONLINE' } else { 'OFFLINE' })))
    Write-Host ("2. Máy chủ thị giác cục bộ (127.0.0.1:{0} · greencity-vision): {1}" -f $VisionPort, ($(if ($visionUp) { 'ONLINE' } else { 'OFFLINE' })))

    if (Test-Path -LiteralPath $envFile -PathType Leaf) {
        Write-Host "`n=== TRẠNG THÁI CÔNG TẮC TÍNH NĂNG AI TRONG backend/.env ==="
        $configured = @{}
        foreach ($line in Get-Content -LiteralPath $envFile) {
            $trimmed = $line.Trim()
            if (-not $trimmed -or $trimmed.StartsWith('#')) { continue }
            $parts = $trimmed -split '=', 2
            if ($parts.Length -eq 2 -and ($aiSwitches -contains $parts[0].Trim())) {
                $val = $parts[1].Trim().ToLowerInvariant()
                $configured[$parts[0].Trim()] = ($val -eq 'true' -or $val -eq '1')
            }
        }
        foreach ($flag in $aiSwitches) {
            $defaultOn = ($flag -in @('AI_DISPATCH_ENABLED', 'AI_HYBRID_RAG_ENABLED', 'AI_STATEFUL_GRAPH_ENABLED', 'AI_CHAT_STREAMING_ENABLED'))
            $isOn = if ($configured.ContainsKey($flag)) { $configured[$flag] } else { $defaultOn }
            Write-Host ("  - {0,-34}: {1}" -f $flag, ($(if ($isOn) { 'ENABLED' } else { 'disabled' })))
        }
    } else {
        Write-Host "`nChưa có backend/.env (hãy sao chép từ backend/.env.example)."
    }
    exit 0
}

if ($Mode -eq 'Vision') {
    $visionScript = Join-Path $PSScriptRoot 'start_ai05_vision.ps1'
    & $visionScript -LlamaServerPath $LlamaServerPath -Port $VisionPort -GpuLayers $GpuLayers
    exit $LASTEXITCODE
}

if (-not $LlamaServerPath) {
    $installed = Get-Command 'llama-server.exe' -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($installed) { $LlamaServerPath = $installed.Source }
}
if (-not $LlamaServerPath -or -not (Test-Path -LiteralPath $LlamaServerPath -PathType Leaf)) {
    throw 'Cần truyền -LlamaServerPath trỏ tới llama-server.exe hoặc thêm llama-server.exe vào PATH.'
}

if (-not $TextModelPath) {
    foreach ($folderName in @('ai-text-model', 'qwen3-4b')) {
        $candidateDir = Join-Path $project (".local\$folderName")
        if (Test-Path -LiteralPath $candidateDir -PathType Container) {
            $candidate = Get-ChildItem -LiteralPath $candidateDir -Filter '*.gguf' | Select-Object -First 1
            if ($candidate) { $TextModelPath = $candidate.FullName; break }
        }
    }
}
if (-not $TextModelPath -or -not (Test-Path -LiteralPath $TextModelPath -PathType Leaf)) {
    throw 'Cần truyền -TextModelPath trỏ tới tệp GGUF của mô hình Qwen3-4B (hoặc đặt trong .local\ai-text-model hoặc .local\qwen3-4b).'
}

$logs = Join-Path $project '.local\ai-text-runtime'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$errorLog = Join-Path $logs "text-$TextPort.stderr.log"
$outLog = Join-Path $logs "text-$TextPort.stdout.log"

$arguments = @(
    '-m', ('"{0}"' -f (Resolve-Path -LiteralPath $TextModelPath).Path),
    '--host', '127.0.0.1',
    '--port', "$TextPort",
    '--alias', 'qwen3-4b',
    '-c', '4096',
    '-np', '1',
    '-ngl', "$GpuLayers"
)

$server = Start-Process -FilePath $LlamaServerPath -ArgumentList $arguments -WindowStyle Hidden -PassThru `
    -RedirectStandardError $errorLog -RedirectStandardOutput $outLog

try {
    Write-Host "Đang khởi động máy chủ văn bản qwen3-4b trên cổng $TextPort..."
    $startup = [Diagnostics.Stopwatch]::StartNew()
    $ready = $false
    while ($startup.Elapsed.TotalSeconds -lt 90) {
        if ($server.HasExited) { throw "Máy chủ văn bản đã dừng. Nhật ký: $errorLog" }
        if (Test-LocalModelEndpoint -Port $TextPort) { $ready = $true; break }
        Start-Sleep -Milliseconds 500
    }
    if (-not $ready) { throw "Máy chủ văn bản chưa phản hồi sau 90 giây. Nhật ký: $errorLog" }
    Write-Host "Máy chủ văn bản qwen3-4b đã sẵn sàng tại http://127.0.0.1:$TextPort. Nhấn Ctrl+C để dừng."
    while (-not $server.WaitForExit(500)) { }
} finally {
    if (-not $server.HasExited) { Stop-Process -InputObject $server }
    $server.Dispose()
}
