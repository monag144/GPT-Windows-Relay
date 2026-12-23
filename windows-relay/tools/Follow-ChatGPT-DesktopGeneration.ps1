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
$scrollStatusPath=Join-Path $env:LOCALAPPDATA 'GPTWindowsRelayDesktop\smart-scroll-status.json'
$script:lastTail=''
$script:lastTailHwnd=[IntPtr]::Zero
$script:followUntil=[DateTime]::MinValue
$script:commandSuppressed=$false
$script:quietUntil=[DateTime]::MinValue
$script:lastGenerating=$false
$script:packetOpenSince=[DateTime]::MinValue
$script:packetLastChange=[DateTime]::MinValue
$script:suppressOpen=$false
$script:lastCommandToken=$null
$script:lastScrollDiagnostic=''
$script:lastScrollWrite=[DateTime]::MinValue
$script:scrollPassCount=0
$script:tailCandidateCount=0
$script:tailReadMode='UNREAD'
function Test-FollowAllowed {
    try {
        foreach($flag in @('.relay-paused','.relay-off','.relay-kill','.relay-kill-hud')){
            if(Test-Path -LiteralPath (Join-Path $relayRoot $flag)){return $false}
        }
        $cfg=Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
        # Do not compete with the sender for composer focus mid-input.
        if(Test-Path -LiteralPath $statusPath){
            $runtime=Get-Content -LiteralPath $statusPath -Raw -Encoding UTF8 | ConvertFrom-Json
            # delivery_active is the current worker latch. The legacy phase
            # can remain DELIVERING after the sender has finished.
            if($runtime.delivery_active -eq $true -or
               ($null -eq $runtime.delivery_active -and $runtime.phase -eq 'DELIVERING')){return $false}
        }
        return ($cfg.armed -eq $true -and $cfg.off -eq $false -and $cfg.auto_read -ne $false -and $cfg.smart_scroll -ne $false)
    }catch{return $false}
}
function Test-ChatAppProcessName([string]$name){
    # Follow any chat-capable foreground app (Claude, Gemini, Grok, ChatGPT, a
    # custom agent). Shells, terminals and plain-text editors are never followed.
    if([string]::IsNullOrWhiteSpace($name)){return $false}
    return ($name -notmatch '^(?i:cmd|conhost|powershell|powershell_ise|pwsh|windowsterminal|wt|openconsole|mintty|bash|wsl|wslhost|notepad|notepad\+\+|wordpad)$')
}
function Get-ForegroundChat {
    $hwnd=[CourierScrollNative]::GetForegroundWindow()
    if($hwnd -eq [IntPtr]::Zero){return $null}
    $window=[System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
    if($null -eq $window){return $null}
    $proc=Get-Process -Id ([int]$window.Current.ProcessId) -ErrorAction SilentlyContinue
    if($null -eq $proc -or -not (Test-ChatAppProcessName $proc.ProcessName)){return $null}
    return @{hwnd=$hwnd;window=$window}
}
function Test-SameForeground($chat){
    return ([CourierScrollNative]::GetForegroundWindow() -eq $chat.hwnd -and (Test-FollowAllowed))
}
function Get-VisibleChatControls($chat){
    # WebView can expose the same control as a button, hyperlink or
    # custom accessible element. Identify it by its semantic metadata.
    $nodes=$chat.window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                                [System.Windows.Automation.Condition]::TrueCondition)
    $generation=@()
    $bottom=@()
    foreach($node in $nodes){
        try{
            if($node.Current.IsOffscreen -or -not $node.Current.IsEnabled){continue}
            $name=([string]$node.Current.Name).Trim()
            $id=([string]$node.Current.AutomationId).Trim()
            $help=([string]$node.Current.HelpText).Trim()
            $kind=[string]$node.Current.ControlType.ProgrammaticName
            if($kind -notin @('ControlType.Button','ControlType.Hyperlink','ControlType.Custom')){continue}
            $generationName='^(?i:stop(?: generating| generation| response| streaming| responding| thinking)(?: (?:response|generation))?)$'
            $bottomName='^(?i:(?:scroll|jump|go) to (?:the )?(?:bottom(?: of (?:the )?(?:conversation|chat))?|end(?: of (?:the )?(?:conversation|chat))?|latest(?: (?:message|response))?|last message)|scroll down|back to bottom|jump down)$'
            if($name -match $generationName -or $help -match $generationName -or
               $id -match '(?i)(?:^|[-_])stop[-_](?:button|generating|streaming|response)(?:[-_]|$)' -or
               ($name -ieq 'Stop' -and $help -match '(?i)generat|stream|response')){
                $generation+= $node
            }
            if($name -match $bottomName -or $help -match $bottomName -or
               $id -match '(?i)(?:^|[-_])(?:scroll|jump|go)[-_](?:to[-_])?(?:bottom|latest|end)(?:[-_]|$)'){
                $bounds=$node.Current.BoundingRectangle
                if($bounds.Width -ge 8 -and $bounds.Height -ge 8){$bottom+= $node}
            }
        }catch{}
    }
    return @{generation=$generation;bottom=$bottom}
}
function Select-TranscriptTail([object[]]$candidates){
    # Prefer the longest conversation document. Identical nested provider
    # reads are not ambiguity; ties between distinct equally good reads are.
    $best=''
    $rank=-1
    $ambiguous=$false
    foreach($candidate in $candidates){
        $body=[string]$candidate.text
        if([string]::IsNullOrEmpty($body)){continue}
        $quality=[int]$candidate.rank
        if($body.Length -gt $best.Length -or
           ($body.Length -eq $best.Length -and $quality -gt $rank)){
            $best=$body
            $rank=$quality
            $ambiguous=$false
        }elseif($body.Length -eq $best.Length -and $quality -eq $rank -and
                $body -cne $best){
            $ambiguous=$true
        }
    }
    if($ambiguous){return ''}
    return $best
}
function Get-TranscriptTail($chat){
    # The native command scanner successfully reads TextPattern documents
    # without requiring IsReadOnlyAttribute to be a literal true. WebView
    # can expose mixed or unsupported range attributes for the conversation
    # document. Accept those for observation, not for arbitrary input.
    $script:tailCandidateCount=0
    $script:tailReadMode='NO_DOCUMENT'
    $condition=[System.Windows.Automation.PropertyCondition]::new(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::Document)
    $docs=$chat.window.FindAll([System.Windows.Automation.TreeScope]::Descendants,$condition)
    $candidates=@()
    foreach($doc in $docs){
        try{
            if($doc.Current.IsOffscreen -or -not $doc.Current.IsEnabled){continue}
            $value=$null
            if($doc.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern,[ref]$value) -and
               -not $value.Current.IsReadOnly){continue}
            $pattern=$null
            if(-not $doc.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern,[ref]$pattern)){continue}
            $whole=$pattern.DocumentRange
            $readonly=$null
            try{$readonly=$whole.GetAttributeValue([System.Windows.Automation.TextPattern]::IsReadOnlyAttribute)}catch{}
            if($readonly -is [bool] -and -not $readonly){continue}
            $rank=if($readonly -is [bool] -and $readonly){1}else{0}
            $body=''
            try{
                $tail=$whole.Clone()
                $start=[System.Windows.Automation.Text.TextPatternRangeEndpoint]::Start
                $end=[System.Windows.Automation.Text.TextPatternRangeEndpoint]::End
                $tail.MoveEndpointByRange($start,$whole,$end)
                [void]$tail.MoveEndpointByUnit($start,[System.Windows.Automation.Text.TextUnit]::Character,-4096)
                $body=[string]$tail.GetText(-1)
            }catch{
                # Some providers support GetText but not range endpoints.
                # Use the same read-only method as the working scanner.
                $body=[string]$whole.GetText(-1)
            }
            if($body.Length -gt 4096){$body=$body.Substring($body.Length-4096)}
            if($body.Length -gt 0){$candidates+=@{text=$body;rank=$rank}}
        }catch{}
    }
    $script:tailCandidateCount=$candidates.Count
    if($candidates.Count -eq 0){return ''}
    $chosen=Select-TranscriptTail $candidates
    $script:tailReadMode=if($chosen.Length -gt 0){'TRANSCRIPT_READ'}else{'AMBIGUOUS_TRANSCRIPT'}
    return $chosen
}
function Get-AppendedTranscriptText([string]$previous,[string]$current){
    # The provider often keeps a final paragraph/newline sentinel while
    # new generated text is inserted immediately before it.
    $previous=[regex]::Replace($previous,'[\r\n\u200B\uFEFF]+$','')
    $current=[regex]::Replace($current,'[\r\n\u200B\uFEFF]+$','')
    if([string]::IsNullOrEmpty($previous) -or [string]::IsNullOrEmpty($current) -or
       $previous -ceq $current){return ''}
    # A different tail is not necessarily generation: browsing history or
    # changing chats can replace the document. Require an actual suffix
    # overlap with new text, not an arbitrary fingerprint change.
    if($current.StartsWith($previous,[StringComparison]::Ordinal)){
        return $current.Substring($previous.Length)
    }
    if($previous.Length -lt 64){return ''}
    $anchor=$previous.Substring($previous.Length-64)
    $at=$current.LastIndexOf($anchor,[StringComparison]::Ordinal)
    if($at -ge 0 -and $at+64 -lt $current.Length){
        return $current.Substring($at+64)
    }
    return ''
}
function Test-PacketOpen([string]$text){
    # True only when the newest packet tag in the text is an opening tag with
    # no closing tag after it. Both tag families the scanner accepts are used.
    if([string]::IsNullOrEmpty($text)){return $false}
    $opens=@('[Windows_Command]','[WINDOWS_COMMAND]','[WINDOWS_ACTION]','[Windows_Action]','[GPT_WINDOWS_ACTION]')
    $closes=@('[/Windows_Command]','[/WINDOWS_COMMAND]','[/WINDOWS_ACTION]','[/Windows_Action]','[/GPT_WINDOWS_ACTION]')
    $lastOpen=-1
    foreach($tag in $opens){$at=$text.LastIndexOf($tag,[StringComparison]::Ordinal); if($at -gt $lastOpen){$lastOpen=$at}}
    if($lastOpen -lt 0){return $false}
    $lastClose=-1
    foreach($tag in $closes){$at=$text.LastIndexOf($tag,[StringComparison]::Ordinal); if($at -gt $lastClose){$lastClose=$at}}
    return ($lastOpen -gt $lastClose)
}
function Test-TranscriptActivity($chat){
    $tail=Get-TranscriptTail $chat
    # Do not erase a usable baseline on a transient provider read failure.
    if([string]::IsNullOrEmpty($tail)){return @{changed=$false;completed=$false;open=$false}}
    $tail=[regex]::Replace($tail,'[\r\n\u200B\uFEFF]+$','')
    $added=''
    $completed=$false
    if($script:lastTailHwnd -eq $chat.hwnd){
        $added=Get-AppendedTranscriptText $script:lastTail $tail
        if($added.Length -gt 0){
            foreach($close in @('[/Windows_Command]','[/WINDOWS_COMMAND]','[/WINDOWS_ACTION]','[/Windows_Action]','[/GPT_WINDOWS_ACTION]')){
                $prefix=$script:lastTail.Substring([Math]::Max(0,$script:lastTail.Length-($close.Length-1)))
                if(($prefix+$added).Contains($close)){$completed=$true;break}
            }
        }
    }
    $script:lastTailHwnd=$chat.hwnd
    $script:lastTail=$tail
    return @{changed=($added.Length -gt 0);completed=$completed;open=(Test-PacketOpen $tail)}
}
function Test-NewAcceptedCommand {
    # The scanner publishes a token after reserving a fresh action. This
    # provides an independent stop signal even when the tail is unreadable.
    try{
        $runtime=Get-Content -LiteralPath $statusPath -Raw -Encoding UTF8 | ConvertFrom-Json
        $token=[string]$runtime.scroll_command_token
        $changed=($null -ne $script:lastCommandToken -and
                  -not [string]::IsNullOrEmpty($token) -and
                  $token -cne $script:lastCommandToken)
        $script:lastCommandToken=$token
        return $changed
    }catch{return $false}
}
function Reset-FollowActivity {
    $script:tailCandidateCount=0
    $script:tailReadMode='UNREAD'
    $script:lastTail=''
    $script:lastTailHwnd=[IntPtr]::Zero
    $script:followUntil=[DateTime]::MinValue
    $script:commandSuppressed=$false
    $script:quietUntil=[DateTime]::MinValue
    $script:lastGenerating=$false
    $script:packetOpenSince=[DateTime]::MinValue
    $script:packetLastChange=[DateTime]::MinValue
    $script:suppressOpen=$false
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
        }catch{
            # An Invoke may already have been dispatched; let the next pass
            # reacquire the control instead of calling another action now.
            return 'BOTTOM_INVOKE_ERROR'
        }
        try{
            $legacy=$null
            if($node.TryGetCurrentPattern([System.Windows.Automation.LegacyIAccessiblePattern]::Pattern,[ref]$legacy) -and
               -not [string]::IsNullOrWhiteSpace([string]$legacy.Current.DefaultAction) -and
               (Test-SameForeground $chat)){
                $legacy.DoDefaultAction()
                return 'BOTTOM_DEFAULT_ACTION'
            }
        }catch{
            # Not all managed UIA versions expose LegacyIAccessiblePattern.
            # Continue to the document fallback if that route is unavailable.
        }
    }
    # Multiple semantic controls do not rule out a unique document scroll.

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
    # Scroll only while a command packet is being written: its opening tag is
    # in the transcript and its closing tag is not yet. Prose, a visible Stop
    # control, and a grace timer never trigger scrolling.
    $chat=Get-ForegroundChat
    if($null -eq $chat){return @{active=$false;hwnd=[IntPtr]::Zero;action='NO_FOREGROUND_CHAT';generation=0;bottom=0;open=$false}}
    $controls=Get-VisibleChatControls $chat
    $active=($controls.generation.Count -gt 0)
    $action='IDLE'
    $open=$false
    if(-not $Inspect){
        $windowChanged=($script:lastTailHwnd -ne [IntPtr]::Zero -and $script:lastTailHwnd -ne $chat.hwnd)
        if($script:lastTailHwnd -ne $chat.hwnd){Reset-FollowActivity}
        $activity=Test-TranscriptActivity $chat
        $accepted=Test-NewAcceptedCommand
        $now=[DateTime]::UtcNow
        $open=[bool]$activity.open
        if($windowChanged){
            # Foreground moved to another window: stop at once. A packet that
            # is already open here is not followed until it has closed.
            $script:suppressOpen=$true
            return @{active=$active;hwnd=$chat.hwnd;action='WINDOW_CHANGED';generation=$controls.generation.Count;bottom=$controls.bottom.Count;open=$false}
        }
        if($open){
            if($script:packetOpenSince -eq [DateTime]::MinValue){
                # A new packet started: it may be followed.
                $script:packetOpenSince=$now
                $script:packetLastChange=$now
                $script:commandSuppressed=$false
            }
            if($activity.changed){$script:packetLastChange=$now}
        }else{
            $script:packetOpenSince=[DateTime]::MinValue
            $script:packetLastChange=[DateTime]::MinValue
            $script:suppressOpen=$false
        }
        if($activity.completed -or $accepted){
            # The closing tag (or a fresh accepted command) ends the packet.
            # Reveal its end once, then stop until the next packet opens.
            if(-not $script:commandSuppressed -and -not $script:suppressOpen){
                $action=Invoke-VerifiedBottom $chat $controls
            }
            $script:commandSuppressed=$true
            $script:packetOpenSince=[DateTime]::MinValue
            $script:packetLastChange=[DateTime]::MinValue
            return @{active=$active;hwnd=$chat.hwnd;action='COMMAND_COMPLETE';generation=$controls.generation.Count;bottom=$controls.bottom.Count;open=$false}
        }
        # Stall guard: a packet that has not changed for 6 seconds is not
        # followed, so a malformed or abandoned opening tag cannot scroll forever.
        $stalled=($open -and $script:packetLastChange -ne [DateTime]::MinValue -and
                  ($now-$script:packetLastChange).TotalSeconds -gt 6)
        if($open -and $script:suppressOpen){
            $action='WINDOW_SUPPRESSED'
        }elseif($stalled){
            $action='PACKET_STALLED'
        }elseif($open){
            $action=Invoke-VerifiedBottom $chat $controls
        }
    }
    return @{active=$active;hwnd=$chat.hwnd;action=$action;generation=$controls.generation.Count;bottom=$controls.bottom.Count;open=$open}
}
function Write-FollowDiagnostic($pass){
    # Record transitions immediately and renew a heartbeat on steady state.
    # Only commit the cache after publication succeeds, so transient errors
    # cannot permanently suppress a retry of the same diagnostic.
    $script:scrollPassCount++
    $key=([string]$pass.action+':'+$pass.generation+':'+$pass.bottom+':'+$pass.active+':'+$pass.open+':'+$script:tailReadMode)
    $now=[DateTime]::UtcNow
    if($key -ceq $script:lastScrollDiagnostic -and
       ($now-$script:lastScrollWrite).TotalSeconds -lt 5){return}
    $temp=$scrollStatusPath+'.'+$PID+'.tmp'
    try{
        $data=[ordered]@{action=$pass.action;generation=$pass.generation;bottom=$pass.bottom;
                       active=$pass.active;packet_open=$pass.open;worker_pid=$PID;owner_pid=$OwnerPid;
                       pass_count=$script:scrollPassCount;tail_mode=$script:tailReadMode;
                       tail_candidates=$script:tailCandidateCount;
                       tail_chars=$script:lastTail.Length;updated_utc=$now.ToString('o')}
        [IO.File]::WriteAllText($temp,($data | ConvertTo-Json -Compress))
        if([IO.File]::Exists($scrollStatusPath)){
            # Windows PowerShell can coerce $null to an empty string when
            # binding a string parameter. Explicit null means no backup.
            [IO.File]::Replace($temp,$scrollStatusPath,[NullString]::Value)
        }else{[IO.File]::Move($temp,$scrollStatusPath)}
        $script:lastScrollDiagnostic=$key
        $script:lastScrollWrite=$now
    }catch{
        # Independent, bounded error evidence; never log transcript text.
        try{
            $errorData=[ordered]@{worker_pid=$PID;exception=$_.Exception.GetType().FullName;
                hresult=$_.Exception.HResult;updated_utc=$now.ToString('o')}
            [IO.File]::WriteAllText(($scrollStatusPath+'.write-error.json'),
                                    ($errorData | ConvertTo-Json -Compress))
        }catch{}
    }finally{
        try{if([IO.File]::Exists($temp)){[IO.File]::Delete($temp)}}catch{}
    }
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
            Write-FollowDiagnostic $pass
            $previous=if($pass.active){$pass.hwnd}else{[IntPtr]::Zero}
            if($pass.hwnd -eq [IntPtr]::Zero){
                Reset-FollowActivity
                [void](Test-NewAcceptedCommand)
            }
        }else{
            # Turning Smart Scroll off resets its session; an active
            # delivery only pauses it, preserving the command-stop latch.
            $previous=[IntPtr]::Zero
            if($cfg.smart_scroll -eq $false){
                Reset-FollowActivity
                [void](Test-NewAcceptedCommand)
                Write-FollowDiagnostic @{action='DISABLED';generation=0;bottom=0;active=$false}
            }else{
                # Consume a command accepted during a delivery pause now,
                # rather than mistaking its delayed token for a command
                # generated in the next response after the result is sent.
                if(Test-NewAcceptedCommand){
                    $script:commandSuppressed=$true
                    $script:followUntil=[DateTime]::MinValue
                    $script:quietUntil=[DateTime]::UtcNow.AddSeconds(3)
                    $script:lastGenerating=$false
                }
                Write-FollowDiagnostic @{action='PAUSED_BY_POLICY';generation=0;bottom=0;active=$false}
            }
        }
    }catch{
        # Provider churn is transient. Do not steal focus or stop the runner.
        $previous=[IntPtr]::Zero
        Write-FollowDiagnostic @{action=('ERROR_'+$_.Exception.GetType().Name);generation=0;bottom=0;active=$false}
    }
    Start-Sleep -Milliseconds $IntervalMilliseconds
}
