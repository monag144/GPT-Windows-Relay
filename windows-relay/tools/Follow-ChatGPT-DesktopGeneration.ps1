# Native ChatGPT generation follower. No keyboard input, mouse coordinates,
# clipboard, browser extension, transcript output or command execution.
[CmdletBinding()]
param(
    [int]$OwnerPid=0,
    [ValidateRange(500,5000)][int]$IntervalMilliseconds=1200,
    [switch]$ProbeOnly
)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class CourierScrollNative {
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
}
'@
$configPath=Join-Path $env:LOCALAPPDATA 'GPTWindowsRelayDesktop\desktop-control.json'
$statusPath=Join-Path $env:LOCALAPPDATA 'GPTWindowsRelayDesktop\runtime-status.json'
$relayRoot=Split-Path -Parent $PSScriptRoot
function Test-FollowAllowed {
    try {
        foreach($flag in @('.relay-paused','.relay-off','.relay-kill','.relay-kill-hud')){
            if(Test-Path -LiteralPath (Join-Path $relayRoot $flag)){return $false}
        }
        $cfg=Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
        # Do not compete with the sender for composer focus mid-input.
        if(Test-Path -LiteralPath $statusPath){
            $runtime=Get-Content -LiteralPath $statusPath -Raw -Encoding UTF8 | ConvertFrom-Json
            if($runtime.phase -eq 'DELIVERING' -or $runtime.delivery_active -eq $true){return $false}
        }
        return ($cfg.armed -eq $true -and $cfg.off -eq $false -and $cfg.auto_read -ne $false)
    }catch{return $false}
}
function Get-ForegroundChat {
    $hwnd=[CourierScrollNative]::GetForegroundWindow()
    if($hwnd -eq [IntPtr]::Zero){return $null}
    $window=[System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
    if($null -eq $window){return $null}
    $proc=Get-Process -Id ([int]$window.Current.ProcessId) -ErrorAction SilentlyContinue
    if($null -eq $proc -or $proc.ProcessName -ine 'ChatGPT'){return $null}
    return @{hwnd=$hwnd;window=$window}
}
function Test-SameForeground($chat){
    return ([CourierScrollNative]::GetForegroundWindow() -eq $chat.hwnd -and (Test-FollowAllowed))
}
function Get-VisibleChatControls($chat){
    $condition=[System.Windows.Automation.PropertyCondition]::new(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::Button)
    $nodes=$chat.window.FindAll([System.Windows.Automation.TreeScope]::Descendants,$condition)
    $generation=@()
    $bottom=@()
    foreach($node in $nodes){
        try{
            if($node.Current.IsOffscreen -or -not $node.Current.IsEnabled){continue}
            $name=([string]$node.Current.Name).Trim()
            $id=([string]$node.Current.AutomationId).Trim()
            $help=([string]$node.Current.HelpText).Trim()
            if($name -match '^(?i:stop generating(?: response)?|stop response(?: generation)?|stop streaming|stop generation)$' -or
               $id -match '^(?i:stop-button|stop-generating(?:-button)?|stop-streaming(?:-button)?)$' -or
               ($name -ieq 'Stop' -and $help -match '(?i)generat|stream|response')){
                $generation+= $node
            }
            if($name -match '^(?i:scroll to (?:the )?bottom(?: of (?:the )?conversation)?|jump to (?:the )?bottom|go to (?:the )?bottom|scroll to (?:the )?latest(?: message)?|jump to (?:the )?latest(?: message)?|scroll down)$' -or
               $id -match '^(?i:scroll-to-bottom(?:-button)?|jump-to-bottom(?:-button)?|scroll-to-latest(?:-button)?)$'){
                $bottom+= $node
            }
        }catch{}
    }
    return @{generation=$generation;bottom=$bottom}
}
function Invoke-VerifiedBottom($chat,$controls){
    if(-not (Test-SameForeground $chat)){return 'INACTIVE'}
    if($controls.bottom.Count -eq 1){
        $node=$controls.bottom[0]
        $invoke=$null
        try{
            if(-not $node.Current.IsOffscreen -and $node.Current.IsEnabled -and
               $node.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern,[ref]$invoke) -and
               (Test-SameForeground $chat)){
                $invoke.Invoke()
                return 'BOTTOM_BUTTON'
            }
        }catch{}
    }
    if($controls.bottom.Count -gt 1){return 'AMBIGUOUS_BOTTOM'}
    # No blind End key or wheel. Only a uniquely identified read-only
    # transcript/document can receive a UIA scroll operation.
    $condition=[System.Windows.Automation.PropertyCondition]::new(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::Document)
    $docs=$chat.window.FindAll([System.Windows.Automation.TreeScope]::Descendants,$condition)
    $eligible=@()
    $textRanges=@()
    foreach($doc in $docs){
        try{
            if($doc.Current.IsOffscreen -or -not $doc.Current.IsEnabled){continue}
            $text=$null
            if(-not $doc.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern,[ref]$text)){continue}
            $readonly=$text.DocumentRange.GetAttributeValue([System.Windows.Automation.TextPattern]::IsReadOnlyAttribute)
            if($readonly -isnot [bool] -or -not $readonly){continue}
            $textRanges+= @{text=$text}
            $scroll=$null
            if($doc.TryGetCurrentPattern([System.Windows.Automation.ScrollPattern]::Pattern,[ref]$scroll) -and
               $scroll.Current.VerticallyScrollable){
                $eligible+= @{scroll=$scroll}
            }
        }catch{}
    }
    if($eligible.Count -eq 1 -and (Test-SameForeground $chat)){
        $scroll=$eligible[0].scroll
        if($scroll.Current.VerticalScrollPercent -ge 99.9){return 'AT_BOTTOM'}
        $scroll.SetScrollPercent(-1,100)
        return 'DOCUMENT_SCROLL'
    }
    # Some native WebView providers expose TextPattern but not ScrollPattern.
    # Scroll the end of the unique read-only document into view without
    # selecting text or sending End to the focused composer.
    if($eligible.Count -eq 0 -and $textRanges.Count -eq 1 -and (Test-SameForeground $chat)){
        try{
            $whole=$textRanges[0].text.DocumentRange
            $tail=$whole.Clone()
            $tail.MoveEndpointByRange([System.Windows.Automation.Text.TextPatternRangeEndpoint]::Start,
                $whole,[System.Windows.Automation.Text.TextPatternRangeEndpoint]::End)
            if(Test-SameForeground $chat){
                $tail.ScrollIntoView($false)
                return 'DOCUMENT_END_RANGE'
            }
        }catch{}
    }
    return 'NO_UNIQUE_SCROLL_CONTROL'
}
function Invoke-FollowPass($previousHwnd,[switch]$Inspect){
    $chat=Get-ForegroundChat
    if($null -eq $chat){return @{active=$false;hwnd=[IntPtr]::Zero;action='NO_FOREGROUND_CHAT';generation=0;bottom=0}}
    $controls=Get-VisibleChatControls $chat
    $active=($controls.generation.Count -gt 0)
    $action='IDLE'
    # Follow continuously while generating, then do one final pass for the
    # tail rendered as the stop control disappears. Never follow idle chats.
    if(-not $Inspect -and ($active -or ($previousHwnd -eq $chat.hwnd -and $controls.generation.Count -eq 0))){
        $action=Invoke-VerifiedBottom $chat $controls
    }
    return @{active=$active;hwnd=$chat.hwnd;action=$action;generation=$controls.generation.Count;bottom=$controls.bottom.Count}
}
if($ProbeOnly){
    $p=Invoke-FollowPass ([IntPtr]::Zero) -Inspect
    Write-Output ('SMART_SCROLL_PROBE='+$p.action)
    Write-Output ('GENERATION_CONTROLS='+$p.generation)
    Write-Output ('BOTTOM_CONTROLS='+$p.bottom)
    exit 0
}
if($OwnerPid -le 0){throw 'SMART_SCROLL_OWNER_REQUIRED'}
$owner=Get-Process -Id $OwnerPid -ErrorAction Stop
$previous=[IntPtr]::Zero
while(-not $owner.HasExited){
    try{
        $cfg=Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if($cfg.off -eq $true){break}
        if(Test-FollowAllowed){
            $pass=Invoke-FollowPass $previous
            $previous=if($pass.active){$pass.hwnd}else{[IntPtr]::Zero}
        }else{$previous=[IntPtr]::Zero}
    }catch{
        # Provider churn is transient. Do not steal focus or stop the runner.
        $previous=[IntPtr]::Zero
    }
    Start-Sleep -Milliseconds $IntervalMilliseconds
}
