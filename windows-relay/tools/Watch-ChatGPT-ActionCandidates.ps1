# Windows Relay — foreground-app command-candidate detector
# READ ONLY. Never executes commands, calls the relay backend, sends UI input or modifies files.
# Candidate text is read into process memory only; no message content or commands are printed.
# Launch from CMD: powershell.exe -NoProfile -ExecutionPolicy Bypass -File "...ps1"
[CmdletBinding()]
param(
    [ValidateRange(1,120)][int]$WatchSeconds=30,
    [ValidateRange(1,5)][int]$IntervalSeconds=2,
    [ValidateRange(100,10000)][int]$MaxElements=5000,
    [switch]$EmitPackets,
    [switch]$SinglePass
)
$ErrorActionPreference='Stop'
# Migration compatibility includes the legacy anchor
# (?m)^[ \t]*\[GPT_WINDOWS_ACTION\]
$pattern='(?m)^[ \t]*\[(?<tag>Windows_Command|WINDOWS_COMMAND|WINDOWS_ACTION|Windows_Action|GPT_WINDOWS_ACTION)\][ \t]*\r?\n(?<body>(?:(?!^[ \t]*\[/?(?:Windows_Command|WINDOWS_COMMAND|WINDOWS_ACTION|Windows_Action|GPT_WINDOWS_ACTION)\][ \t]*\r?$)[\s\S])*?)\r?\n[ \t]*\[/\k<tag>\][ \t]*(?=\r?$)'
$maxPacketChars=65000
$maxDocumentChars=350000
$maxUnique=200
$seen=New-Object 'System.Collections.Generic.HashSet[string]'
$counts=@{scan=0; documents=0; candidates=0; invalid=0; errors=0; new=0; baseline=0}
$hashAlgo=[System.Security.Cryptography.SHA256]::Create()
try {
    Add-Type -AssemblyName UIAutomationClient -ErrorAction Stop
    Add-Type -AssemblyName UIAutomationTypes -ErrorAction Stop
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class RelayForegroundWindow {
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
}
'@ -ErrorAction Stop
}catch{
    Write-Output 'RESULT=UIA_ASSEMBLIES_UNAVAILABLE'
    exit 3
}
function Test-RelayCandidate([string]$body){
    if($body.Length -gt $maxPacketChars){return $null}
    try{$obj=$body | ConvertFrom-Json -ErrorAction Stop}catch{return $null}
    if($null -eq $obj -or $obj -is [array]){return $null}
    $names=@($obj.PSObject.Properties.Name)
    if($obj.version -ne 1 -or $obj.platform -cne 'windows' -or $obj.action -cne 'EXEC'){return $null}
    if($obj.id -isnot [string] -or $obj.id -cnotmatch '^[A-Za-z0-9._:-]{1,128}$'){return $null}
    $session=$obj.session
    if($null -eq $session){$session='default'}
    if($session -isnot [string] -or $session -cnotmatch '^[A-Za-z0-9._:-]{1,128}$'){return $null}
    $shell=$obj.shell
    if($null -eq $shell){$shell='powershell'}
    if($shell -isnot [string] -or @('cmd','python','powershell','pwsh') -cnotcontains $shell){return $null}
    $fields=0
    foreach($field in @('command','command_lines','command_b64')){
        if($names -contains $field -and $null -ne $obj.$field){$fields++}
    }
    if($fields -ne 1){return $null}
    if($null -ne $obj.command -and ($obj.command -isnot [string] -or [string]::IsNullOrWhiteSpace($obj.command))){return $null}
    if($null -ne $obj.command_lines){
        if($obj.command_lines -isnot [array] -or $obj.command_lines.Count -eq 0){return $null}
        foreach($line in $obj.command_lines){if($line -isnot [string]){return $null}}
    }
    if($null -ne $obj.command_b64){
        if($obj.command_b64 -isnot [string] -or -not $obj.command_b64){return $null}
        try{
            $bytes=[Convert]::FromBase64String($obj.command_b64)
            $utf8=New-Object System.Text.UTF8Encoding($false,$true)
            $decoded=$utf8.GetString($bytes)
            if([string]::IsNullOrWhiteSpace($decoded)){return $null}
        }catch{return $null}
    }
    if($names -contains 'timeout' -and ($obj.timeout -isnot [int] -and $obj.timeout -isnot [long])){return $null}
    if($names -contains 'timeout' -and ($obj.timeout -lt 1 -or $obj.timeout -gt 300)){return $null}
    # One exact, harmless CMD packet is permitted as a native smoke canary.
    # A user message can spoof UIA text, so this is not general authorization.
    $safeSmoke=(
        $obj.id -ceq 'PCE18-KATANA-OPTEST-003' -and
        $session -ceq 'katana.native' -and
        $shell -ceq 'cmd' -and
        $obj.command -is [string] -and
        $obj.command -ceq 'echo PCE18_OPERATION_003_SUCCESS' -and
        $names.Count -eq 7 -and
        @($names|Where-Object{$_ -cnotin @('version','platform','id','session','action','shell','command')}).Count -eq 0
    )
    return @{id=$obj.id; session=$session; shell=$shell; safeSmoke=$safeSmoke}
}
# The background monitor deliberately reads one foreground app only.  It does
# not discover packets in background windows, and it ignores shells so command
# text in a terminal cannot become an unattended input source.
function Find-ForegroundCommandWindow {
    $hwnd=[RelayForegroundWindow]::GetForegroundWindow()
    if($hwnd -eq [IntPtr]::Zero){return $null}
    try{
        $item=[System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
        if($null -eq $item -or $item.Current.IsOffscreen -or -not $item.Current.IsEnabled){return $null}
        $pidValue=[int]$item.Current.ProcessId
        if($pidValue -le 0){return $null}
        $proc=Get-Process -Id $pidValue -ErrorAction SilentlyContinue
        if($null -eq $proc){return $null}
        # Same exclusion list as Send-Foreground-TextResult.ps1 (Test-ChatAppProcessName).
        if($proc.ProcessName -match '^(cmd|conhost|powershell|powershell_ise|pwsh|windowsterminal|wt|openconsole|mintty|bash|wsl|wslhost|notepad|notepad\+\+|wordpad)$'){return $null}
        return $item
    }catch{$counts.errors++;return $null}
}
# Kept as a compatibility diagnostic for existing launcher/test integrations.
function Find-ChatGPTWindows {
    $item=Find-ForegroundCommandWindow
    $found=New-Object System.Collections.ArrayList
    if($null -ne $item){
        try{
            $proc=Get-Process -Id ([int]$item.Current.ProcessId) -ErrorAction SilentlyContinue
            if($proc -and $proc.ProcessName -ieq 'ChatGPT'){[void]$found.Add($item)}
        }catch{$counts.errors++}
    }
    return ,$found
}
function Read-VisibleCandidates($window){
    $nodes=$window.FindAll([System.Windows.Automation.TreeScope]::Descendants,[System.Windows.Automation.Condition]::TrueCondition)
    $limit=[Math]::Min([int]$nodes.Count,$MaxElements)
    $results=New-Object System.Collections.ArrayList
    $visibleText=New-Object System.Collections.Generic.List[string]
    for($i=0;$i -lt $limit;$i++){
        try{
            $node=$nodes.Item($i)
            $type=[string]$node.Current.ControlType.ProgrammaticName
            if($node.Current.IsOffscreen -or -not $node.Current.IsEnabled -or $node.Current.IsPassword){continue}
            if($type -notin @('ControlType.Text','ControlType.Edit','ControlType.Document')){continue}
            $bounds=$node.Current.BoundingRectangle
            if($bounds.Width -le 0 -or $bounds.Height -le 0){continue}
            $value=''
            if($type -eq 'ControlType.Text'){$value=[string]$node.Current.Name}
            else {
                $tp=$null
                if($node.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern,[ref]$tp)){$value=[string]$tp.DocumentRange.GetText(-1)}
                elseif($node.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern,[ref]$tp)){$value=[string]$tp.Current.Value}
                else{$value=[string]$node.Current.Name}
            }
            if([string]::IsNullOrEmpty($value)){continue}
            $counts.documents++
            if($value.Length -gt $maxDocumentChars){
                $value=$value.Substring($value.Length-$maxDocumentChars)
            }
            [void]$visibleText.Add($value)
            foreach($match in [regex]::Matches($value,$pattern)){
                if($match.Value.Length -gt $maxPacketChars){$counts.invalid++;continue}
                $data=Test-RelayCandidate ([string]$match.Groups['body'].Value)
                if($null -eq $data){$counts.invalid++;continue}
                $payloadBytes=[Text.Encoding]::UTF8.GetBytes($match.Value)
                $hash=[BitConverter]::ToString($hashAlgo.ComputeHash($payloadBytes)).Replace('-','').ToLowerInvariant()
                [void]$results.Add(@{id=$data.id; session=$data.session; shell=$data.shell; hash=$hash; safeSmoke=$data.safeSmoke; packet=$match.Value})
            }
        }catch{$counts.errors++}
    }
    # Some frameworks split rendered text across accessible nodes.  Parse the
    # bounded foreground text as a second view, while deduplicating by packet
    # fingerprint below in the runner.
    $joined=[string]::Join("`n",$visibleText)
    if($joined.Length -gt $maxDocumentChars){$joined=$joined.Substring($joined.Length-$maxDocumentChars)}
    foreach($match in [regex]::Matches($joined,$pattern)){
        if($match.Value.Length -gt $maxPacketChars){$counts.invalid++;continue}
        $data=Test-RelayCandidate ([string]$match.Groups['body'].Value)
        if($null -eq $data){$counts.invalid++;continue}
        $payloadBytes=[Text.Encoding]::UTF8.GetBytes($match.Value)
        $hash=[BitConverter]::ToString($hashAlgo.ComputeHash($payloadBytes)).Replace('-','').ToLowerInvariant()
        [void]$results.Add(@{id=$data.id; session=$data.session; shell=$data.shell; hash=$hash; safeSmoke=$data.safeSmoke; packet=$match.Value})
    }
    return ,$results
}
Write-Output 'FOREGROUND_APP_CANDIDATE_MONITOR_V1'
Write-Output 'MODE=DETECTION_ONLY_NO_COMMAND_EXECUTION_NO_HTTP_NO_COMPOSER_WRITE'
Write-Output 'ORIGIN=UNVERIFIED_UIA_TEXT'
Write-Output ('WATCH_SECONDS='+$WatchSeconds)
$clock=[Diagnostics.Stopwatch]::StartNew()
$first=$true
$foundApp=$false
$lastWindowHandle=0
$foundChatGPT=$false
while($clock.Elapsed.TotalSeconds -lt $WatchSeconds){
    $counts.scan++
    try{
        $window=Find-ForegroundCommandWindow
        if($null -ne $window){$foundApp=$true;$lastWindowHandle=[int64]$window.Current.NativeWindowHandle}
        if($null -ne $window){
            try{$proc=Get-Process -Id ([int]$window.Current.ProcessId) -ErrorAction SilentlyContinue;if($proc -and $proc.ProcessName -ieq 'ChatGPT'){$foundChatGPT=$true}}catch{}
            $candidateList=Read-VisibleCandidates $window
            foreach($candidate in $candidateList){
                $counts.candidates++
                $key=$candidate.id+':'+$candidate.hash
                if($seen.Count -ge $maxUnique -and -not $seen.Contains($key)){continue}
                if(-not $seen.Add($key)){continue}
                $classification=if($first){'BASELINE_UNTRUSTED'}else{'NEW_UNTRUSTED'}
                if($first){$counts.baseline++}else{$counts.new++}
                Write-Output ('CANDIDATE_ID='+$candidate.id)
                Write-Output ('CANDIDATE_SESSION='+$candidate.session)
                Write-Output ('CANDIDATE_SHELL='+$candidate.shell)
                Write-Output ('CANDIDATE_FINGERPRINT='+$candidate.hash.Substring(0,16))
                Write-Output ('CANDIDATE_STATUS='+$classification)
                if($EmitPackets){
                    # Full packet is emitted only to the explicitly launched
                    # native local relay process, never to the default probe.
                    $encoded=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($candidate.packet))
                    Write-Output ('CANDIDATE_PACKET_B64='+$encoded)
                }
                $smokeLabel=if($candidate.safeSmoke){'TRUE'}else{'FALSE'}
                Write-Output ('CANDIDATE_SAFE_SMOKE_MATCH='+$smokeLabel)
            }
        }
    }catch{$counts.errors++}
    $first=$false
    if($SinglePass){break}
    $remaining=$WatchSeconds-$clock.Elapsed.TotalSeconds
    if($remaining -gt 0){Start-Sleep -Milliseconds ([Math]::Min(1000*$IntervalSeconds,[int]($remaining*1000)))}
}
Write-Output ('FOREGROUND_APP_FOUND='+$foundApp)
Write-Output ('FOREGROUND_WINDOW_HANDLE='+$lastWindowHandle)
# Legacy line remains for older local runners; it is diagnostic only.
Write-Output ('CHATGPT_APP_FOUND='+$foundChatGPT)
Write-Output ('SCANS='+$counts.scan)
Write-Output ('DOCUMENT_READS='+$counts.documents)
Write-Output ('VALID_FRAME_MATCHES='+$counts.candidates)
Write-Output ('DISTINCT_BASELINE_CANDIDATES='+$counts.baseline)
Write-Output ('DISTINCT_NEW_CANDIDATES='+$counts.new)
Write-Output ('INVALID_FRAME_CANDIDATES='+$counts.invalid)
Write-Output ('UIA_ERRORS='+$counts.errors)
Write-Output 'ASSISTANT_AUTHORSHIP_VERIFIED=NO'
Write-Output 'EXECUTIONS=0'
Write-Output 'RESULT=READ_ONLY_DETECTION_COMPLETE'
$hashAlgo.Dispose()
