# PCE22 controlled AUTO READ preview activation from isolated, qualified PR36.
# Do not merge main or enable Auto Send or Auto Read. Retain the exact-source journal and HUD.
# Run from CMD after the last old-relay output has been delivered/acknowledged.
# No git reset, stash, merge, force checkout, file delete, or app COM access.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$ExpectedCommit
)
$ErrorActionPreference='Stop'
$project=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
if((Split-Path $project -Leaf) -cne 'Windows Relay PR36'){throw 'NOT_ISOLATED_PR36_WORKTREE'}
$native=Join-Path $project 'windows-relay\desktop_native_relay.py'
$hud=Join-Path $project 'windows-relay\hud.py'
$nativeTools=Join-Path $project 'windows-relay'
if(-not(Test-Path -LiteralPath $native -PathType Leaf) -or
   -not(Test-Path -LiteralPath $hud -PathType Leaf)){
    throw 'QUALIFIED_NATIVE_OR_HUD_SOURCE_MISSING'
}
$gitHead=(& git -C $project rev-parse HEAD).Trim()
if($LASTEXITCODE -ne 0 -or $gitHead -cne $ExpectedCommit){
    throw ('SOURCE_HEAD_MISMATCH='+$gitHead)
}
$dirty=@(& git -C $project status --porcelain --untracked-files=no)
if($LASTEXITCODE -ne 0 -or $dirty.Count -ne 0){
    throw 'TRACKED_WORKTREE_DIRTY_REFUSE_ACTIVATION'
}
$python=(Get-Command python.exe -ErrorAction Stop).Source
$stateFile=Join-Path $env:LOCALAPPDATA 'GPTWindowsRelayDesktop\state.json'
if(Test-Path -LiteralPath $stateFile){
    $state=Get-Content -LiteralPath $stateFile -Raw -Encoding UTF8 | ConvertFrom-Json
    if($state.active_action -and $state.active_action.status -eq 'INFLIGHT'){
        throw 'NATIVE_COMMAND_INFLIGHT_REFUSE_RESTART'
    }
    foreach($item in $state.outbound_deliveries.PSObject.Properties){
        if($item.Value.phase -eq 'SUBMITTING'){
            throw ('INFLIGHT_DELIVERY_REFUSE_RESTART='+$item.Name)
        }
    }
}
Write-Output ('QUALIFIED_HEAD='+$gitHead)
Write-Output 'RESTART_PLAN=STOP_NATIVE_RELOAD_ORIGINAL_HUD_START_NATIVE_VERIFY_HASH'
# The one-shot launcher has already qualified every suite and GUI case.
# A fresh source-bound receipt makes running the HTTP tests twice unnecessary.
$proofPath=Join-Path $env:LOCALAPPDATA 'GPTWindowsRelayDesktop\qualification-pr36.json'
if(-not(Test-Path -LiteralPath $proofPath -PathType Leaf)){
    throw 'PCE22_QUALIFICATION_PROOF_MISSING_NO_RESTART'
}
$proof=Get-Content -LiteralPath $proofPath -Raw -Encoding UTF8 | ConvertFrom-Json
if($proof.version -ne 1 -or $proof.status -cne 'PASS' -or
   $proof.source_head -cne $ExpectedCommit -or $proof.worktree -ne $project){
    throw 'PCE22_QUALIFICATION_PROOF_SOURCE_MISMATCH_NO_RESTART'
}
$age=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()-[long]$proof.completed_epoch
if($age -lt 0 -or $age -gt 600){
    throw 'PCE22_QUALIFICATION_PROOF_EXPIRED_NO_RESTART'
}
$sourceBindings=@(
    @{path=$native; expected=$proof.native_sha256},
    @{path=$hud; expected=$proof.hud_sha256},
    @{path=(Join-Path $nativeTools 'tools\Read-Foreground-Action.ps1'); expected=$proof.reader_sha256}
)
foreach($binding in $sourceBindings){
    $actual=(Get-FileHash -LiteralPath $binding.path -Algorithm SHA256).Hash.ToLowerInvariant()
    if($actual -cne [string]$binding.expected){
        throw 'PCE22_QUALIFICATION_PROOF_FILE_MISMATCH_NO_RESTART'
    }
}
Write-Output 'PCE22_QUALIFICATION_PROOF=PASS_FRESH_SOURCE_MATCH'
# Consumed BEFORE side effects, prohibiting retry without fresh qualification.
Remove-Item -LiteralPath $proofPath -Force -ErrorAction Stop
Write-Output 'PCE22_QUALIFICATION_PROOF=CONSUMED'
# Default both automatic modes to OFF at preview cutover. The operator
# enables AUTO READ separately through the new HUD after verification.
& $python -B $native auto-read-off | Out-Null
& $python -B $native auto-send-off | Out-Null
& $python -B $native off | Out-Null
$released=$false
for($i=0;$i -lt 40;$i++){
    & $python -B $native check-running | Out-Null
    if($LASTEXITCODE -eq 0){$released=$true;break}
    Start-Sleep -Milliseconds 250
}
if(-not $released){throw 'OLD_NATIVE_STILL_RUNNING_NO_NEW_PROCESS'}
Write-Output 'OLD_NATIVE_STOPPED=TRUE'
# Retire ONLY canonical HUD Python processes whose CLI uses exactly these
# two repo paths. Do not kill terminal, Notepad, user apps or unknown HUDs.
$oldProject=Join-Path (Split-Path $project -Parent) 'Windows Relay'
$pr34Project=Join-Path (Split-Path $project -Parent) 'Windows Relay PR34'
$pr35Project=Join-Path (Split-Path $project -Parent) 'Windows Relay PR35'
$allowed=@(
    [IO.Path]::GetFullPath((Join-Path $oldProject 'windows-relay\hud.py')),
    [IO.Path]::GetFullPath((Join-Path $pr34Project 'windows-relay\hud.py')),
    [IO.Path]::GetFullPath((Join-Path $pr35Project 'windows-relay\hud.py')),
    [IO.Path]::GetFullPath($hud)
)
# Exact process CLI validation: never stop unrelated user applications.
$candidates=@()
foreach($proc in @(Get-CimInstance Win32_Process -ErrorAction Stop |
                   Where-Object {$_.Name -in @('python.exe','pythonw.exe')})){
    foreach($path in $allowed){
        if(([string]$proc.CommandLine).IndexOf(('"'+$path+'"'),
                     [StringComparison]::OrdinalIgnoreCase) -ge 0){
            $candidates+=,$proc
            break
        }
    }
}
if($candidates.Count -gt 4){throw 'MULTIPLE_CANONICAL_HUDS_REQUIRE_MANUAL_INSPECTION'}
foreach($proc in $candidates){
    Stop-Process -Id ([int]$proc.ProcessId) -Force -ErrorAction Stop
}
Write-Output ('OLD_CANONICAL_HUDS_CLOSED='+$candidates.Count)
& $python -B $native hud-mode | Out-Null
# arm only updates a policy JSON file; it does NOT start the singleton.
# restart starts the verified source after the old lock was released.
& $python -B $native restart | Out-Null
if($LASTEXITCODE -ne 0){throw 'NEW_NATIVE_RESTART_COMMAND_FAILED'}
& $python -B $native check-running | Out-Null
if($LASTEXITCODE -ne 10){throw 'NEW_NATIVE_NOT_RUNNING'}
$expectedHash=(Get-FileHash -LiteralPath $native -Algorithm SHA256).Hash.ToLowerInvariant()
$statusFile=Join-Path $env:LOCALAPPDATA 'GPTWindowsRelayDesktop\runtime-status.json'
$verified=$false
for($i=0;$i -lt 40;$i++){
    if(Test-Path -LiteralPath $statusFile){
        $status=Get-Content -LiteralPath $statusFile -Raw -Encoding UTF8 | ConvertFrom-Json
        if($status.runner_source_sha256 -ceq $expectedHash){$verified=$true;break}
    }
    Start-Sleep -Milliseconds 250
}
if(-not $verified){throw 'NEW_NATIVE_SOURCE_HASH_UNVERIFIED'}
Write-Output ('NEW_NATIVE_SOURCE_HASH='+$expectedHash)
$reconcile=Join-Path $project 'windows-relay\tools\Reconcile-OriginalDesktopHUD.ps1'
$out=@(& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $reconcile)
if($LASTEXITCODE -ne 0 -or ($out -notcontains 'ORIGINAL_HUD_RUNNING_COUNT=1')){
    throw ('HUD_RECONCILIATION_UNCONFIRMED '+($out -join ' | '))
}
Write-Output 'NEW_CANONICAL_HUD_COUNT=1'
# FORCE READ works with Auto Send OFF. Deliver results later using FORCE SEND.
& $python -B $native auto-send-off | Out-Null
if($LASTEXITCODE -ne 0){throw 'AUTO_SEND_OFF_NOT_CONFIRMED'}
Write-Output 'AUTO_READ=OFF_OPERATOR_MAY_ENABLE'
Write-Output 'AUTO_SEND=OFF'
Write-Output 'FORCE_READ=HUD_PRESENT_OPERATOR_CLICK_REQUIRED'
Write-Output 'PCE22_AUTO_READ_PREVIEW=ACTIVATED; NO_MAIN_WORKTREE_MUTATION=TRUE'
