# 글을 자동으로 올리도록 Windows 작업 스케줄러에 등록합니다.
#
#   등록:  powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1
#   해제:  powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1 -Remove
#
# 매일 shop.yaml 의 schedule.time 에 프로그램을 깨웁니다. 올리는 요일인지는 프로그램이 판단하고,
# 그 시각에 PC 가 꺼져 있었으면 다음에 켰을 때 실행합니다.
# 관리자 권한은 필요 없습니다 (현재 사용자 계정으로 등록).
#
# ※ 네이버·티스토리는 브라우저 창을 띄워 올리므로 "로그인해 있는 동안"에만 돕니다.
#    PC 가 켜져 있고 윈도우에 로그인된 상태여야 합니다(화면 잠금은 괜찮습니다).

param(
    [string]$TaskName = "ShopPromo-AutoPost",
    [string]$Time     = "",
    [switch]$Remove
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot

if ($Remove) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "[OK] 예약 작업 '$TaskName' 을 삭제했습니다."
    } else {
        Write-Host "[--] '$TaskName' 이라는 예약 작업이 없습니다."
    }
    exit 0
}

# 가상환경이 있으면 그 파이썬을, 없으면 시스템 파이썬을 쓴다
$VenvDir = Join-Path $ProjectRoot ".venv\Scripts"
if (Test-Path (Join-Path $VenvDir "python.exe")) {
    $Python  = Join-Path $VenvDir "python.exe"
    $PythonW = Join-Path $VenvDir "pythonw.exe"
} else {
    $Found = Get-Command python.exe -ErrorAction SilentlyContinue
    if (-not $Found) {
        Write-Error "python 을 찾지 못했습니다. Python 을 설치하거나 .venv 를 만들어주세요."
    }
    $Python  = $Found.Source
    $PythonW = Join-Path (Split-Path -Parent $Python) "pythonw.exe"
}
if (-not (Test-Path $PythonW)) { $PythonW = $Python }

# 실행 시각: 따로 주지 않으면 shop.yaml 의 schedule.time 을 읽는다
if (-not $Time) {
    Push-Location $ProjectRoot
    try {
        $Time = & $Python -c "from promo.config import load_config; s = load_config().schedule; print('%02d:%02d' % (s.hour, s.minute))"
    } finally {
        Pop-Location
    }
    if ($LASTEXITCODE -ne 0 -or -not $Time) {
        Write-Error "shop.yaml 에서 실행 시각을 읽지 못했습니다. 'python -m promo check' 로 설정을 확인해 주세요."
    }
    $Time = "$Time".Trim()
}

Write-Host "프로젝트 : $ProjectRoot"
Write-Host "파이썬   : $PythonW"
Write-Host "실행시각 : 매일 $Time (올리는 요일인지는 프로그램이 shop.yaml 을 보고 판단)"

$Action = New-ScheduledTaskAction `
    -Execute $PythonW `
    -Argument "-m promo run" `
    -WorkingDirectory $ProjectRoot

$Trigger = New-ScheduledTaskTrigger -Daily -At $Time

# PC 가 꺼져 있었으면 켜졌을 때 실행, 인터넷이 될 때만
$Settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -RunOnlyIfNetworkAvailable `
    -DontStopIfGoingOnBatteries `
    -AllowStartIfOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
    -MultipleInstances IgnoreNew

if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "[..] 기존 작업을 덮어씁니다."
}

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "가게 홍보 글을 네이버 블로그·티스토리·인스타그램에 자동으로 올린다" | Out-Null

Write-Host ""
Write-Host "[OK] 예약 작업 '$TaskName' 등록 완료."
Write-Host ""
Write-Host "지금 바로 한 번 돌려보려면 (올리는 날이 아니면 아무것도 안 합니다):"
Write-Host "    Start-ScheduledTask -TaskName $TaskName"
Write-Host "실행 기록:"
Write-Host "    $ProjectRoot\logs"
Write-Host "최근 결과:"
Write-Host "    python -m promo status"
