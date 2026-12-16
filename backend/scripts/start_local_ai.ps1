[CmdletBinding()]
param(
    [ValidateSet('Check', 'Text', 'Vision', 'Stack')]
    [string]$Mode = 'Check',
    [string]$LlamaServerPath,
    [string]$TextModelPath,
    [ValidateRange(1, 65535)][int]$TextPort = 9931,
    [ValidateRange(1, 65535)][int]$VisionPort = 9932,
    [ValidateRange(1, 65535)][int]$EmbeddingPort = 9933,
    [ValidateRange(1, 65535)][int]$RerankerPort = 9934,
    [ValidateRange(1, 65535)][int]$QdrantPort = 6333,
    [ValidateRange(0, 99)][int]$GpuLayers = 99,
    [switch]$GpuEmbeddings,
    [switch]$NoWait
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
    'AI_KNOWLEDGE_CENTER_ENABLED',
    'AI_MEMORY_ENABLED',
    'AI_ANALYTICS_FORECAST_ENABLED',
    'AI_QUALITY_EVAL_ENABLED',
    'ASSISTANT_ENABLED'
)

function Test-LocalModelEndpoint([int]$Port, [string]$HealthPath = '/health') {
    try {
        $res = Invoke-WebRequest -Uri "http://127.0.0.1:$Port$HealthPath" -UseBasicParsing -TimeoutSec 2
        return ($res.StatusCode -eq 200)
    } catch {
        return $false
    }
}

if ($Mode -eq 'Check') {
    Write-Host '=== KIỂM TRA SẴN SÀNG HẠ TẦNG AI GREENCITY ==='
    $textUp = Test-LocalModelEndpoint -Port $TextPort
    $visionUp = Test-LocalModelEndpoint -Port $VisionPort
    $embedUp = Test-LocalModelEndpoint -Port $EmbeddingPort
    $rerankUp = Test-LocalModelEndpoint -Port $RerankerPort
    $qdrantUp = Test-LocalModelEndpoint -Port $QdrantPort -HealthPath '/healthz'
    Write-Host ("1. Máy chủ văn bản cục bộ (127.0.0.1:{0} · qwen3-4b):             {1}" -f $TextPort, ($(if ($textUp) { 'ONLINE' } else { 'OFFLINE (dùng dự phòng tất định)' })))
    Write-Host ("2. Máy chủ thị giác cục bộ (127.0.0.1:{0} · greencity-vision):    {1}" -f $VisionPort, ($(if ($visionUp) { 'ONLINE' } else { 'OFFLINE' })))
    Write-Host ("3. Máy chủ Embedding BGE-M3 (127.0.0.1:{0} · bge-m3):             {1}" -f $EmbeddingPort, ($(if ($embedUp) { 'ONLINE' } else { 'OFFLINE (dùng Hybrid Dense nội bộ)' })))
    Write-Host ("4. Máy chủ Reranker (127.0.0.1:{0} · bge-reranker-v2-m3):         {1}" -f $RerankerPort, ($(if ($rerankUp) { 'ONLINE' } else { 'OFFLINE (dùng Cross-Feature Reranker)' })))
    Write-Host ("5. Vector Database Qdrant (127.0.0.1:{0} · greencity_guides):     {1}" -f $QdrantPort, ($(if ($qdrantUp) { 'ONLINE' } else { 'OFFLINE (dùng PostgreSQL + Hybrid RRF)' })))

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
            $defaultOn = ($flag -in @('AI_WORKFLOW_AGENT_ENABLED', 'AI_DISPATCH_ENABLED', 'AI_HYBRID_RAG_ENABLED', 'AI_STATEFUL_GRAPH_ENABLED', 'AI_CHAT_STREAMING_ENABLED', 'AI_KNOWLEDGE_CENTER_ENABLED', 'AI_MEMORY_ENABLED', 'AI_ANALYTICS_FORECAST_ENABLED', 'AI_QUALITY_EVAL_ENABLED'))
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
    if ($installed) {
        $LlamaServerPath = $installed.Source
    } else {
        $running = Get-Process -Name 'llama-server' -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($running) { $LlamaServerPath = $running.Path }
    }
}
if (-not $LlamaServerPath) {
    $fallbackLlama = Join-Path $env:LOCALAPPDATA 'Packages\OpenAI.Codex_2p2nqsd0c76g0\LocalCache\Local\GreenCityAI\runtime\llama-server.exe'
    if (Test-Path -LiteralPath $fallbackLlama -PathType Leaf) { $LlamaServerPath = $fallbackLlama }
}
if (-not $LlamaServerPath -or -not (Test-Path -LiteralPath $LlamaServerPath -PathType Leaf)) {
    throw 'Cần truyền -LlamaServerPath trỏ tới llama-server.exe hoặc thêm llama-server.exe vào PATH.'
}

if ($Mode -eq 'Stack') {
    $runtimeLogs = Join-Path $project '.local\ai-stack-runtime'
    New-Item -ItemType Directory -Path $runtimeLogs -Force | Out-Null

    if (-not (Test-LocalModelEndpoint -Port $QdrantPort -HealthPath '/healthz')) {
        $qdrantDir = Join-Path $project '.local\qdrant'
        $qdrantExe = Join-Path $qdrantDir 'qdrant.exe'
        if (-not (Test-Path -LiteralPath $qdrantExe -PathType Leaf)) {
            throw "Chưa tìm thấy qdrant.exe tại $qdrantExe."
        }
        $storageDir = (Join-Path $qdrantDir 'storage') -replace '\\', '/'
        $snapshotsDir = (Join-Path $qdrantDir 'snapshots') -replace '\\', '/'
        New-Item -ItemType Directory -Path (Join-Path $qdrantDir 'storage') -Force | Out-Null
        New-Item -ItemType Directory -Path (Join-Path $qdrantDir 'snapshots') -Force | Out-Null
        $cfgPath = Join-Path $qdrantDir 'config.yaml'
        $cfgContent = @(
            'log_level: INFO',
            'telemetry_disabled: true',
            'storage:',
            "  storage_path: $storageDir",
            "  snapshots_path: $snapshotsDir",
            'service:',
            '  host: 127.0.0.1',
            "  http_port: $QdrantPort",
            '  grpc_port: 6334'
        ) -join "`n"
        [IO.File]::WriteAllText($cfgPath, $cfgContent)
        $qOut = Join-Path $runtimeLogs "qdrant-$QdrantPort.stdout.log"
        $qErr = Join-Path $runtimeLogs "qdrant-$QdrantPort.stderr.log"
        $qProc = Start-Process -FilePath $qdrantExe -ArgumentList @('--config-path', ('"{0}"' -f $cfgPath), '--disable-telemetry') `
            -WorkingDirectory $qdrantDir -WindowStyle Hidden -PassThru -RedirectStandardOutput $qOut -RedirectStandardError $qErr
        $sw = [Diagnostics.Stopwatch]::StartNew()
        while ($sw.Elapsed.TotalSeconds -lt 45) {
            if ($qProc.HasExited) { throw "Qdrant dừng sớm. Nhật ký: $qErr" }
            if (Test-LocalModelEndpoint -Port $QdrantPort -HealthPath '/healthz') { break }
            Start-Sleep -Milliseconds 400
        }
        if (-not (Test-LocalModelEndpoint -Port $QdrantPort -HealthPath '/healthz')) {
            throw "Qdrant chưa sẵn sàng trên cổng $QdrantPort. Nhật ký: $qErr"
        }
    }

    if (-not (Test-LocalModelEndpoint -Port $EmbeddingPort)) {
        $embedModel = Join-Path $project '.local\ai-models\bge-m3-Q8_0.gguf'
        if (-not (Test-Path -LiteralPath $embedModel -PathType Leaf)) {
            throw "Chưa tìm thấy mô hình BGE-M3 tại $embedModel."
        }
        $eOut = Join-Path $runtimeLogs "bge-m3-$EmbeddingPort.stdout.log"
        $eErr = Join-Path $runtimeLogs "bge-m3-$EmbeddingPort.stderr.log"
        $embedDevice = if ($GpuEmbeddings) { 'Vulkan0' } else { 'none' }
        $embedGpuLayers = if ($GpuEmbeddings) { '99' } else { '0' }
        $eArgs = @(
            '-m', ('"{0}"' -f $embedModel),
            '--alias', 'bge-m3',
            '--embeddings',
            '--pooling', 'cls',
            '--embd-normalize', '2',
            '--device', $embedDevice,
            '--gpu-layers', $embedGpuLayers,
            '-t', '8',
            '-c', '2048',
            '-b', '1024',
            '-ub', '1024',
            '-np', '4',
            '--offline',
            '--no-ui',
            '--host', '127.0.0.1',
            '--port', "$EmbeddingPort"
        )
        $eProc = Start-Process -FilePath $LlamaServerPath -ArgumentList $eArgs `
            -WindowStyle Hidden -PassThru -RedirectStandardOutput $eOut -RedirectStandardError $eErr
        $sw = [Diagnostics.Stopwatch]::StartNew()
        while ($sw.Elapsed.TotalSeconds -lt 60) {
            if ($eProc.HasExited) { throw "BGE-M3 dừng sớm. Nhật ký: $eErr" }
            if (Test-LocalModelEndpoint -Port $EmbeddingPort) { break }
            Start-Sleep -Milliseconds 400
        }
        if (-not (Test-LocalModelEndpoint -Port $EmbeddingPort)) {
            throw "BGE-M3 chưa sẵn sàng trên cổng $EmbeddingPort. Nhật ký: $eErr"
        }
    }

    if (-not (Test-LocalModelEndpoint -Port $RerankerPort)) {
        $rerankModel = Join-Path $project '.local\ai-models\bge-reranker-v2-m3-Q8_0.gguf'
        if (-not (Test-Path -LiteralPath $rerankModel -PathType Leaf)) {
            throw "Chưa tìm thấy mô hình BGE-Reranker tại $rerankModel."
        }
        $rOut = Join-Path $runtimeLogs "bge-reranker-$RerankerPort.stdout.log"
        $rErr = Join-Path $runtimeLogs "bge-reranker-$RerankerPort.stderr.log"
        $rArgs = @(
            '-m', ('"{0}"' -f $rerankModel),
            '--alias', 'bge-reranker-v2-m3',
            '--reranking',
            '--pooling', 'rank',
            '--device', 'none',
            '--gpu-layers', '0',
            '-t', '8',
            '-c', '4096',
            '-b', '2048',
            '-ub', '2048',
            '-np', '4',
            '--offline',
            '--no-ui',
            '--host', '127.0.0.1',
            '--port', "$RerankerPort"
        )
        $rProc = Start-Process -FilePath $LlamaServerPath -ArgumentList $rArgs `
            -WindowStyle Hidden -PassThru -RedirectStandardOutput $rOut -RedirectStandardError $rErr
        $sw = [Diagnostics.Stopwatch]::StartNew()
        while ($sw.Elapsed.TotalSeconds -lt 60) {
            if ($rProc.HasExited) { throw "BGE-Reranker dừng sớm. Nhật ký: $rErr" }
            if (Test-LocalModelEndpoint -Port $RerankerPort) { break }
            Start-Sleep -Milliseconds 400
        }
        if (-not (Test-LocalModelEndpoint -Port $RerankerPort)) {
            throw "BGE-Reranker chưa sẵn sàng trên cổng $RerankerPort. Nhật ký: $rErr"
        }
    }

    & $PSCommandPath -Mode Check -TextPort $TextPort -VisionPort $VisionPort -EmbeddingPort $EmbeddingPort -RerankerPort $RerankerPort -QdrantPort $QdrantPort
    if ($NoWait) {
        exit 0
    }
    Write-Host 'Cụm dịch vụ Qdrant (6333) + BGE-M3 (9933) + BGE-Reranker (9934) đang chạy nền. Nhấn Ctrl+C để dừng.'
    while ($true) {
        Start-Sleep -Seconds 5
    }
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
