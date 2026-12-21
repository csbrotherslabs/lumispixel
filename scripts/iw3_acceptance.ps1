# Run from the repository root in the activated local virtual environment.
param(
    [switch]$FullScale,
    [string]$BaselineLog = "",
    [string]$CandidateLog = ""
)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
if ($env:LUMISPIXEL_TEST_SQLITE -in @("1", "true", "yes", "on")) {
    throw "IW3 acceptance requires local PostgreSQL."
}
if (($BaselineLog -eq "") -xor ($CandidateLog -eq "")) {
    throw "Supply both benchmark logs or neither."
}
$python = (Get-Command python -ErrorAction Stop).Source
$reportDir = Join-Path (Get-Location) ("iw3-acceptance-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
New-Item -ItemType Directory -Path $reportDir | Out-Null
$results = @()
$originalScale = $env:IW3_SCALE_FULL

function Invoke-Gate([string]$Name, [string[]]$Arguments, [bool]$NoSkips = $false) {
    $stdout = Join-Path $reportDir "$Name.stdout.log"
    $stderr = Join-Path $reportDir "$Name.stderr.log"
    Write-Host "Running $Name"
    $watch = [System.Diagnostics.Stopwatch]::StartNew()
    $process = Start-Process -FilePath $python -ArgumentList $Arguments -NoNewWindow -Wait -PassThru -RedirectStandardOutput $stdout -RedirectStandardError $stderr
    $watch.Stop()
    Get-Content $stdout | Write-Host
    Get-Content $stderr | Write-Host
    $combined = ((Get-Content $stdout -Raw) + (Get-Content $stderr -Raw))
    $passed = ($process.ExitCode -eq 0) -and (-not ($NoSkips -and $combined -match 'skipped\s*=\s*[1-9]'))
    $script:results += [pscustomobject]@{ gate=$Name; passed=$passed; exit_code=$process.ExitCode;
        seconds=[math]::Round($watch.Elapsed.TotalSeconds, 2) }
}

$common = @("--settings=config.settings_test", "--noinput")
try {
    $env:IW3_SCALE_FULL = if ($FullScale) { "1" } else { "0" }
    Invoke-Gate "internal" (@("manage.py", "test", "apps.internal_ops") + $common)
    Invoke-Gate "shared" (@("manage.py", "test", "apps.accounts", "apps.notifications", "apps.automation",
      "apps.core.tests_help_center", "apps.core.test_help_center_v2", "apps.core.test_account_navigation",
      "apps.core.test_public_rendering_performance", "apps.core.test_internal_performance",
      "apps.core.test_ip1_targets", "apps.core.test_ip2_shared_performance", "apps.core.test_iw3_profile_report",
      "apps.core.test_release_schema", "apps.core.test_deployment_preflight") + $common)
    Invoke-Gate "domain" (@("manage.py", "test", "apps.billing", "apps.ai_engine",
      "apps.dashboard.tests_financial_automation", "apps.dashboard.tests_billing_account",
      "apps.galleries.test_storage_isolation", "apps.galleries.test_storage_quota") + $common)
    Invoke-Gate "concurrency" (@("manage.py", "test", "apps.internal_ops.security_concurrency_acceptance") + $common) $true
    Invoke-Gate "browser" (@("manage.py", "test", "apps.internal_ops.support_browser_acceptance") + $common) $true
    Invoke-Gate "worker" (@("manage.py", "test", "apps.internal_ops.support_worker_acceptance") + $common) $true
    Invoke-Gate "scale" (@("manage.py", "test", "apps.internal_ops.iw3_scale_acceptance") + $common) $true
    Invoke-Gate "schema" @("manage.py", "makemigrations", "--check", "--dry-run", "--settings=config.settings_test")
    if ($BaselineLog -ne "") {
        $before = '"' + (Resolve-Path $BaselineLog).Path + '"'
        $after = '"' + (Resolve-Path $CandidateLog).Path + '"'
        Invoke-Gate "latency" @("scripts/iw3_profile_report.py", $before, $after, "--require-targets")
    } else {
        $results += [pscustomobject]@{ gate="latency"; passed=$null; exit_code=$null; seconds=0 }
    }
} finally {
    $env:IW3_SCALE_FULL = $originalScale
    $results | ConvertTo-Json -Depth 4 | Set-Content (Join-Path $reportDir "summary.json")
    $results | Format-Table -AutoSize | Out-Host
    Write-Host "Reports: $reportDir"
}
if (@($results | Where-Object { $_.passed -eq $false }).Count -gt 0) { exit 1 }
if ($BaselineLog -eq "") { Write-Host "Latency acceptance not run: supply matched baseline and candidate logs." }
