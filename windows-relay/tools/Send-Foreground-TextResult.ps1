# Command Courier foreground UIA destination. No configured input source required.
# Sends the already-owned native result to the focused writable text field.
# App-independent text insertion; Send button activation is only attempted
# when there is a unique explicit Send/Submit button in the same window.
[CmdletBinding(DefaultParameterSetName='Deliver')]
param(
    [Parameter(Mandatory=$true,ParameterSetName='Deliver')][string]$NativeResultPath,
    [Parameter(Mandatory=$true,ParameterSetName='Deliver')][string]$NativeActionId,
    [Parameter(Mandatory=$true,ParameterSetName='Deliver')][string]$NativeReceiptMarker,
    [Parameter(ParameterSetName='Deliver')][switch]$SubmitExistingOnly,
    [Parameter(ParameterSetName='Deliver')][switch]$InspectPendingDraft,
    [Parameter(Mandatory=$true,ParameterSetName='Capture')][switch]$CaptureOutputTarget
)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class CourierForegroundInput {
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr handle,out uint processId);
    [StructLayout(LayoutKind.Sequential)] public struct INPUT {public uint type; public INPUTUNION U;}
    [StructLayout(LayoutKind.Explicit)] public struct INPUTUNION {
        [FieldOffset(0)] public MOUSEINPUT mi;
        [FieldOffset(0)] public KEYBDINPUT ki;
    }
    [StructLayout(LayoutKind.Sequential)] public struct MOUSEINPUT {
        public int dx; public int dy; public uint mouseData; public uint dwFlags;
        public uint time; public UIntPtr dwExtraInfo;
    }
    [StructLayout(LayoutKind.Sequential)] public struct KEYBDINPUT {
        public ushort wVk; public ushort wScan; public uint dwFlags;
        public uint time; public UIntPtr dwExtraInfo;
    }
    [DllImport("user32.dll", SetLastError=true)]
    public static extern uint SendInput(uint count,INPUT[] inputs,int size);
    public static int InputSize(){return Marshal.SizeOf(typeof(INPUT));}
    public static uint TypeUnicode(string body){
        if(String.IsNullOrEmpty(body)) return 0;
        INPUT[] keys=new INPUT[body.Length*2];
        for(int i=0;i<body.Length;i++){
            keys[i*2].type=1; keys[i*2].U.ki.wScan=body[i];
            keys[i*2].U.ki.dwFlags=0x0004;
            keys[i*2+1].type=1; keys[i*2+1].U.ki.wScan=body[i];
            keys[i*2+1].U.ki.dwFlags=0x0004|0x0002;
        }
        return SendInput((uint)keys.Length,keys,Marshal.SizeOf(typeof(INPUT)));
    }
    [DllImport("user32.dll")] public static extern bool GetCursorPos(out POINT point);
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int x,int y);
    [DllImport("user32.dll")] public static extern void mouse_event(uint flags,uint dx,uint dy,uint data,UIntPtr extra);
    [StructLayout(LayoutKind.Sequential)] public struct POINT {public int X;public int Y;}
}
'@

function Test-EligibleEditor($window,$node){
    if($null -eq $node){return $false}
    try{
        if(-not $node.Current.IsEnabled -or $node.Current.IsOffscreen -or
           $node.Current.IsPassword){return $false}
        $kind=[string]$node.Current.ControlType.ProgrammaticName
        if($kind -notin @('ControlType.Edit','ControlType.Document')){return $false}
        $bounds=$node.Current.BoundingRectangle
        $root=$window.Current.BoundingRectangle
        if($bounds.Width -lt 8 -or $bounds.Height -lt 8 -or
           $bounds.Left -lt $root.Left -or $bounds.Top -lt $root.Top -or
           $bounds.Right -gt $root.Right -or $bounds.Bottom -gt $root.Bottom){
            return $false
        }
        $walk=[System.Windows.Automation.TreeWalker]::RawViewWalker
        $rootId=($window.GetRuntimeId() -join ',')
        $cursor=$node
        $belongs=$false
        for($depth=0;$depth -lt 60 -and $null -ne $cursor;$depth++){
            if(($cursor.GetRuntimeId() -join ',') -ceq $rootId){
                $belongs=$true
                break
            }
            $cursor=$walk.GetParent($cursor)
        }
        if(-not $belongs){return $false}
        $value=$null
        $text=$null
        $supportsValue=$node.TryGetCurrentPattern(
            [System.Windows.Automation.ValuePattern]::Pattern,[ref]$value)
        $supportsText=$node.TryGetCurrentPattern(
            [System.Windows.Automation.TextPattern]::Pattern,[ref]$text)
        if($supportsValue -and $value.Current.IsReadOnly){return $false}
        if($supportsText){
            try{
                $readonly=$text.DocumentRange.GetAttributeValue(
                    [System.Windows.Automation.TextPattern]::IsReadOnlyAttribute)
                if($readonly -is [bool] -and $readonly){return $false}
            }catch{}
        }
        return ($supportsValue -or $supportsText)
    }catch{
        return $false
    }
}

function Focus-CandidateEditor($window,$editor,[IntPtr]$handle){
    Assert-RunnerAllowed
    Assert-OutputPolicyUnchanged
    if([CourierForegroundInput]::GetForegroundWindow() -ne $handle -or
       -not (Test-EligibleEditor $window $editor)){return $false}
    $expected=($editor.GetRuntimeId() -join ',')
    try{
        $editor.SetFocus()
        Start-Sleep -Milliseconds 100
    }catch{}
    $focused=[System.Windows.Automation.AutomationElement]::FocusedElement
    if($null -ne $focused -and $focused.Current.HasKeyboardFocus -and
       ($focused.GetRuntimeId() -join ',') -ceq $expected){return $true}

    # Some Electron/Scintilla editors do not honor UIA SetFocus. Click the
    # center of the VERIFIED editor, not any screen coordinate guessed from
    # a specific application's geometry or the Enter/Send control.
    if([CourierForegroundInput]::GetForegroundWindow() -ne $handle){return $false}
    # A provider's clickable point must actually hit this editor (or its
    # descendant). Never click through a HUD, dialog or overlapping control.
    $point=New-Object System.Windows.Point
    if(-not $editor.TryGetClickablePoint([ref]$point)){return $false}
    $x=[int][Math]::Round($point.X)
    $y=[int][Math]::Round($point.Y)
    $hit=[System.Windows.Automation.AutomationElement]::FromPoint($point)
    $walker=[System.Windows.Automation.TreeWalker]::RawViewWalker
    $hitEditor=$false
    for($depth=0;$depth -lt 60 -and $null -ne $hit;$depth++){
        if(($hit.GetRuntimeId() -join ',') -ceq $expected){$hitEditor=$true;break}
        $hit=$walker.GetParent($hit)
    }
    if(-not $hitEditor){return $false}
    $root=$window.Current.BoundingRectangle
    if($x -lt $root.Left -or $x -ge $root.Right -or
       $y -lt $root.Top -or $y -ge $root.Bottom){return $false}
    $saved=New-Object CourierForegroundInput+POINT
    if(-not [CourierForegroundInput]::GetCursorPos([ref]$saved)){return $false}
    try{
        Assert-RunnerAllowed
        Assert-OutputPolicyUnchanged
        if([CourierForegroundInput]::GetForegroundWindow() -ne $handle){return $false}
        if(-not [CourierForegroundInput]::SetCursorPos($x,$y)){return $false}
        [CourierForegroundInput]::mouse_event([uint32]2,0,0,0,[UIntPtr]::Zero)
        Start-Sleep -Milliseconds 45
        [CourierForegroundInput]::mouse_event([uint32]4,0,0,0,[UIntPtr]::Zero)
    }finally{
        [void][CourierForegroundInput]::SetCursorPos($saved.X,$saved.Y)
    }
    Start-Sleep -Milliseconds 120
    if([CourierForegroundInput]::GetForegroundWindow() -ne $handle){return $false}
    $focused=[System.Windows.Automation.AutomationElement]::FocusedElement
    return ($null -ne $focused -and $focused.Current.HasKeyboardFocus -and
            ($focused.GetRuntimeId() -join ',') -ceq $expected)
}

$script:outputTargetPath=Join-Path $env:LOCALAPPDATA 'GPTWindowsRelayDesktop\output-target.json'
$script:outputPolicyRaw=$null
$script:outputPolicy=$null
$script:targetProbe='NO_ELIGIBLE_EDITOR'

function Get-OutputPolicyRaw {
    if(-not (Test-Path -LiteralPath $script:outputTargetPath)){return ''}
    return [IO.File]::ReadAllText($script:outputTargetPath)
}

function Initialize-OutputPolicy {
    $script:outputPolicyRaw=Get-OutputPolicyRaw
    if($script:outputPolicyRaw -eq ''){
        $script:outputPolicy=@{mode='auto'}
    }else{
        $script:outputPolicy=$script:outputPolicyRaw | ConvertFrom-Json
    }
    if($script:outputPolicy.mode -notin @('auto','selected','selecting','blocked')){
        throw 'OUTPUT_POLICY_INVALID'
    }
}

function Assert-OutputPolicyUnchanged {
    if($null -ne $script:outputPolicyRaw -and
       (Get-OutputPolicyRaw) -cne $script:outputPolicyRaw){
        throw 'OUTPUT_SELECTION_CHANGED'
    }
}

function Get-OutputIdentity($target){
    $p=Get-Process -Id ([int]$target.window.Current.ProcessId) -ErrorAction Stop
    $identity=if($target.native){'hwnd:'+([IntPtr]$target.nativeHwnd).ToInt64()}
              else{'uia:'+$target.runtimeId}
    return [ordered]@{version=1;mode='selected';hwnd=([IntPtr]$target.handle).ToInt64();
        pid=$p.Id;started=$p.StartTime.ToUniversalTime().Ticks.ToString();
        field=$identity;app=$p.ProcessName}
}

function Test-SelectedOutput($target){
    Assert-OutputPolicyUnchanged
    if($script:outputPolicy.mode -eq 'auto'){return $true}
    if($script:outputPolicy.mode -ne 'selected'){return $false}
    $actual=Get-OutputIdentity $target
    $wanted=$script:outputPolicy
    # ChatGPT recreates its HWND and UIA editor across updates and navigation.
    # Explicit ChatGPT selection means the live foreground app's composer.
    if([string]$wanted.app -ieq 'ChatGPT'){
        return (-not $target.native -and [string]$actual.app -ieq 'ChatGPT')
    }
    return ($actual.hwnd -eq $wanted.hwnd -and $actual.pid -eq $wanted.pid -and
        $actual.started -ceq [string]$wanted.started -and $actual.field -ceq [string]$wanted.field)
}

function Resolve-FocusedNativeOutput($window,[IntPtr]$hwnd,$proc,[switch]$AllowUnique,[IntPtr]$SelectedChild=[IntPtr]::Zero){
    # An opaque ChatGPT host HWND is not a proven chat composer. Native
    # fallback is only a text insertion route for ordinary native editors.
    if($null -eq $proc -or $proc.ProcessName -ieq 'ChatGPT'){return $null}
    if(-not ('CourierNativeEditor' -as [type])){
        . (Join-Path $PSScriptRoot 'Courier-NativeEditor.ps1')
    }else{
        # The helper defines PowerShell functions in its caller scope.
        # Native resolution below deliberately uses only the loaded type.
    }
    $child=[CourierNativeEditor]::FocusedChild($hwnd)
    if($SelectedChild -ne [IntPtr]::Zero){
        if(-not [CourierNativeEditor]::Writable($hwnd,$SelectedChild)){return $null}
        $child=$SelectedChild
    }elseif(-not [CourierNativeEditor]::Writable($hwnd,$child)){
        if(-not $AllowUnique){return $null}
        $choices=@([CourierNativeEditor]::Children($hwnd,'EDIT'))
        if($choices.Count -ne 1){return $null}
        $child=[IntPtr]$choices[0]
    }
    if(-not [CourierNativeEditor]::Writable($hwnd,$child)){return $null}
    if([CourierNativeEditor]::FocusedChild($hwnd) -ne $child){
        Assert-RunnerAllowed
        Assert-OutputPolicyUnchanged
        # SetFocus via UIA, if exposed, rather than a coordinate guess.
        try{
            $element=[System.Windows.Automation.AutomationElement]::FromHandle($child)
            $element.SetFocus()
            Start-Sleep -Milliseconds 100
        }catch{}
        if([CourierForegroundInput]::GetForegroundWindow() -ne $hwnd -or
           [CourierNativeEditor]::FocusedChild($hwnd) -ne $child){
            $script:targetProbe='NATIVE_EDITOR_FOCUS_NOT_VERIFIED'
            return $null
        }
        $script:autoFocused=$true
    }
    $script:targetProbe='NATIVE_FOCUSED_EDITOR'
    return @{window=$window;editor=$null;handle=$hwnd;native=$true;
             nativeHwnd=$child;runtimeId='native';hasValue=$false;hasText=$false}
}

function Get-LiveSelectedChatComposer {
    $hwnd=[CourierForegroundInput]::GetForegroundWindow()
    if($hwnd -eq [IntPtr]::Zero){
        $script:targetProbe='SELECTED_CHATGPT_NOT_FOREGROUND'
        return $null
    }
    $window=[System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
    if($null -eq $window){return $null}
    $proc=Get-Process -Id ([int]$window.Current.ProcessId) -ErrorAction SilentlyContinue
    if($null -eq $proc -or $proc.ProcessName -ine 'ChatGPT'){
        $script:targetProbe='SELECTED_CHATGPT_NOT_FOREGROUND'
        return $null
    }
    $nodes=$window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                           [System.Windows.Automation.Condition]::TrueCondition)
    $named=@()
    $all=@()
    foreach($node in $nodes){
        try{
            if(-not (Test-EligibleEditor $window $node)){continue}
            $all+= $node
            if([string]$node.Current.Name -match '(?i)ask chatgpt|ask anything|message|prompt|compose|write.*message'){
                $named+= $node
            }
        }catch{}
    }
    if($named.Count -eq 1){$editor=$named[0]}
    elseif($all.Count -eq 1){$editor=$all[0]}
    else{
        $script:targetProbe=if($all.Count -eq 0){'NO_WRITABLE_EDITOR'}else{'MULTIPLE_WRITABLE_EDITORS'}
        return $null
    }
    if(-not $editor.Current.HasKeyboardFocus){
        if(-not (Focus-CandidateEditor $window $editor $hwnd)){
            $script:targetProbe='EDITOR_FOCUS_NOT_VERIFIED'
            return $null
        }
        $script:autoFocused=$true
    }
    $target=Get-ForegroundEditable -FocusedOnly
    if($null -eq $target -or -not (Test-SelectedOutput $target)){
        $script:targetProbe='SELECTED_FIELD_FOCUS_FAILED'
        return $null
    }
    return $target
}

function Get-SelectedOutputEditable {
    $wanted=$script:outputPolicy
    if([string]$wanted.app -ieq 'ChatGPT'){
        return (Get-LiveSelectedChatComposer)
    }
    $hwnd=[CourierForegroundInput]::GetForegroundWindow()
    # Never activate a background app or substitute a different field.
    if($hwnd -eq [IntPtr]::Zero -or $hwnd.ToInt64() -ne [long]$wanted.hwnd){
        $script:targetProbe='SELECTED_WINDOW_NOT_FOREGROUND'
        return $null
    }
    $window=[System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
    if($null -eq $window){return $null}
    $proc=Get-Process -Id ([int]$window.Current.ProcessId) -ErrorAction Stop
    if($proc.Id -ne [int]$wanted.pid -or
       $proc.StartTime.ToUniversalTime().Ticks.ToString() -cne [string]$wanted.started){
        $script:targetProbe='SELECTED_WINDOW_EXPIRED'
        return $null
    }
    if($proc.ProcessName -match '^(?i:cmd|powershell|pwsh|windowsterminal|openconsole|conhost|wt)$'){
        $script:targetProbe='PROTECTED_OR_UNKNOWN_APP'
        return $null
    }
    if([string]$wanted.field -match '^hwnd:([0-9]+)$'){
        $child=[IntPtr]([long]$Matches[1])
        return (Resolve-FocusedNativeOutput $window $hwnd $proc -SelectedChild $child)
    }
    if([string]$wanted.field -notmatch '^uia:'){
        $script:targetProbe='SELECTED_FIELD_EXPIRED'
        return $null
    }
    $expected=([string]$wanted.field).Substring(4)
    $focused=[System.Windows.Automation.AutomationElement]::FocusedElement
    if((Test-EligibleEditor $window $focused) -and
       ($focused.GetRuntimeId() -join ',') -ceq $expected){
        return (Get-ForegroundEditable -FocusedOnly)
    }
    $nodes=$window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                           [System.Windows.Automation.Condition]::TrueCondition)
    $found=@(foreach($node in $nodes){
        try{
            if(($node.GetRuntimeId() -join ',') -ceq $expected -and
               (Test-EligibleEditor $window $node)){$node}
        }catch{}
    })
    if($found.Count -ne 1){
        $script:targetProbe='SELECTED_FIELD_EXPIRED'
        return $null
    }
    if(-not (Focus-CandidateEditor $window $found[0] $hwnd)){
        $script:targetProbe='SELECTED_FIELD_FOCUS_FAILED'
        return $null
    }
    $script:autoFocused=$true
    $target=Get-ForegroundEditable -FocusedOnly
    if($null -eq $target -or -not (Test-SelectedOutput $target)){
        $script:targetProbe='SELECTED_FIELD_FOCUS_FAILED'
        return $null
    }
    return $target
}

function Get-ForegroundEditable([switch]$FocusedOnly) {
    $hwnd=[CourierForegroundInput]::GetForegroundWindow()
    if($hwnd -eq [IntPtr]::Zero){return $null}
    $window=[System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
    if($null -eq $window){return $null}
    # Terminal text panes must not execute result-body code as keystrokes.
    $proc=Get-Process -Id ([int]$window.Current.ProcessId) -ErrorAction SilentlyContinue
    if($null -eq $proc -or $proc.ProcessName -match
       '^(?i:cmd|powershell|pwsh|windowsterminal|openconsole|conhost|wt)$'){
        $script:targetProbe='PROTECTED_OR_UNKNOWN_APP'
        return $null
    }
    $focused=[System.Windows.Automation.AutomationElement]::FocusedElement
    $editor=$null
    if(Test-EligibleEditor $window $focused){
        $editor=$focused
    }else{
        $native=$null
        try{$native=Resolve-FocusedNativeOutput $window $hwnd $proc}catch{}
        if($null -ne $native){return $native}
        if($FocusedOnly){
            $script:targetProbe='FOCUSED_FIELD_NOT_WRITABLE'
            return $null
        }
        # Do not demand an already-clicked composer. Discover a single
        # visible writable Edit/Document target from the FOREGROUND app.
        $all=New-Object System.Collections.ArrayList
        $named=New-Object System.Collections.ArrayList
        $descendants=$window.FindAll(
            [System.Windows.Automation.TreeScope]::Descendants,
            [System.Windows.Automation.Condition]::TrueCondition)
        foreach($node in $descendants){
            if(-not (Test-EligibleEditor $window $node)){continue}
            [void]$all.Add($node)
            if([string]$node.Current.Name -match
               '(?i)ask chatgpt|ask anything|message|prompt|compose|write.*message'){
                [void]$named.Add($node)
            }
        }
        if($named.Count -eq 1){$editor=$named[0]}
        elseif($all.Count -eq 1){$editor=$all[0]}
        elseif($all.Count -eq 0){
            try{$native=Resolve-FocusedNativeOutput $window $hwnd $proc -AllowUnique}catch{$native=$null}
            if($null -ne $native){return $native}
            $script:targetProbe='NO_WRITABLE_EDITOR'
            return $null
        }else{
            $script:targetProbe='MULTIPLE_WRITABLE_EDITORS'
            return $null
        }
        if(-not (Focus-CandidateEditor $window $editor $hwnd)){
            $script:targetProbe='EDITOR_FOCUS_NOT_VERIFIED'
            return $null
        }
        $script:autoFocused=$true
    }
    if([CourierForegroundInput]::GetForegroundWindow() -ne $hwnd -or
       -not $editor.Current.HasKeyboardFocus){return $null}
    $value=$null
    $text=$null
    $hasValue=$editor.TryGetCurrentPattern(
        [System.Windows.Automation.ValuePattern]::Pattern,[ref]$value)
    $hasText=$editor.TryGetCurrentPattern(
        [System.Windows.Automation.TextPattern]::Pattern,[ref]$text)
    if($hasValue -and $value.Current.IsReadOnly){return $null}
    $script:targetProbe='UIA_FOCUSED_EDITOR'
    return @{window=$window;editor=$editor;handle=$hwnd;
             runtimeId=($editor.GetRuntimeId() -join ',');
             value=$value;text=$text;hasValue=$hasValue;hasText=$hasText}
}

function Read-EditorText($target){
    # A UIA ValuePattern can stay stale after Electron processes SendInput.
    # Consult both fresh ValuePattern and TextPattern; prefer a nonempty
    # editable body over placeholder or stale ValuePattern text.
    $node=$target.editor
    $v=$null
    $t=$null
    $value=''
    $doc=''
    if($node.TryGetCurrentPattern(
        [System.Windows.Automation.ValuePattern]::Pattern,[ref]$v)){
        try{$value=[string]$v.Current.Value}catch{}
    }
    if($node.TryGetCurrentPattern(
        [System.Windows.Automation.TextPattern]::Pattern,[ref]$t)){
        try{$doc=[string]$t.DocumentRange.GetText(-1)}catch{}
    }
    if($doc.Length -gt $value.Length){return $doc}
    return $value
}

function Test-EditorContainsMarker($target,[string]$marker){
    # UIA patterns are queried fresh after each input batch; React editors
    # can replace their underlying UIA elements during an update.
    $node=$target.editor
    $items=New-Object System.Collections.ArrayList
    [void]$items.Add($node)
    try{
        $current=[System.Windows.Automation.AutomationElement]::FocusedElement
        if($null -ne $current -and
           ($current.GetRuntimeId() -join ',') -cne $target.runtimeId){
            # A retargeting React editor is only admissible if the focused
            # replacement is still within the same foreground window.
            if(Test-EligibleEditor $target.window $current){[void]$items.Add($current)}
        }
    }catch{}
    foreach($item in $items){
        try{
            $v=$null
            if($item.TryGetCurrentPattern(
                    [System.Windows.Automation.ValuePattern]::Pattern,[ref]$v)){
                if(([string]$v.Current.Value).Contains($marker)){return $true}
            }
        }catch{}
        try{
            $t=$null
            if($item.TryGetCurrentPattern(
                    [System.Windows.Automation.TextPattern]::Pattern,[ref]$t)){
                if($null -ne $t.DocumentRange.FindText($marker,$false,$false)){
                    return $true
                }
            }
        }catch{}
    }
    return $false
}

function Test-EmptyOrPlaceholder([string]$value){
    if([string]::IsNullOrWhiteSpace($value)){return $true}
    return ($value.Trim() -match
            '^(?i:ask chatgpt|ask anything|ask a question|message|type a message|send a message|write a message)$')
}

function Assert-CurrentTarget($target){
    Assert-OutputPolicyUnchanged
    if($target.background){
        # Send-only recovery may invoke an already-owned ChatGPT draft
        # without taking the foreground. This route never types or clicks.
        $window=[System.Windows.Automation.AutomationElement]::FromHandle($target.handle)
        if($null -eq $window -or
           ($window.GetRuntimeId() -join ',') -cne ($target.window.GetRuntimeId() -join ',') -or
           ($target.editor.GetRuntimeId() -join ',') -cne $target.runtimeId -or
           -not (Test-EligibleEditor $window $target.editor) -or
           -not (Test-ChatGPTSubmissionTarget $target) -or
           -not (Test-SelectedOutput $target)){
            throw 'FOCUSED_EDITOR_CHANGED_DURING_INPUT'
        }
        return
    }
    if([CourierForegroundInput]::GetForegroundWindow() -ne $target.handle){
        throw 'FOREGROUND_TARGET_CHANGED_DURING_INPUT'
    }
    if($target.native){
        if(-not [CourierNativeEditor]::Writable($target.handle,$target.nativeHwnd) -or
           [CourierNativeEditor]::FocusedChild($target.handle) -ne $target.nativeHwnd){
            throw 'FOCUSED_EDITOR_CHANGED_DURING_INPUT'
        }
        if(-not (Test-SelectedOutput $target)){throw 'OUTPUT_SELECTION_CHANGED'}
        return
    }
    $fresh=[System.Windows.Automation.AutomationElement]::FocusedElement
    if($null -eq $fresh -or -not $fresh.Current.HasKeyboardFocus -or
       ($fresh.GetRuntimeId() -join ',') -cne $target.runtimeId){
        throw 'FOCUSED_EDITOR_CHANGED_DURING_INPUT'
    }
    if($fresh.Current.IsPassword -or -not $fresh.Current.IsEnabled -or
       -not (Test-EligibleEditor $target.window $fresh)){
        throw 'FOCUSED_EDITOR_BECAME_PROTECTED'
    }
    if(-not (Test-SelectedOutput $target)){throw 'OUTPUT_SELECTION_CHANGED'}
}

function Find-SendButton($target){
    $candidates=New-Object System.Collections.ArrayList
    $nodes=$target.window.FindAll(
        [System.Windows.Automation.TreeScope]::Descendants,
        [System.Windows.Automation.Condition]::TrueCondition)
    foreach($node in $nodes){
        try{
            if($node.Current.ControlType -ne
               [System.Windows.Automation.ControlType]::Button){continue}
            if($node.Current.IsOffscreen -or -not $node.Current.IsEnabled){continue}
            if([string]$node.Current.Name -notmatch '^(?i:send|send message|send prompt|submit)$' -and
               [string]$node.Current.AutomationId -notmatch '^(?i:send-button|send-message-button|composer-send-button)$'){
                continue
            }
            $bounds=$node.Current.BoundingRectangle
            if($bounds.Width -lt 8 -or $bounds.Height -lt 8){continue}
            [void]$candidates.Add($node)
        }catch{}
    }
    if($candidates.Count -eq 1){return $candidates[0]}
    return $null
}

function Test-TranscriptMarker($target,$nonce){
    $nodes=$target.window.FindAll(
        [System.Windows.Automation.TreeScope]::Descendants,
        [System.Windows.Automation.Condition]::TrueCondition)
    foreach($node in $nodes){
        try{
            if($node.Current.ControlType -ne
               [System.Windows.Automation.ControlType]::Document){continue}
            if($node.Current.IsOffscreen){continue}
            $pattern=$null
            if(-not $node.TryGetCurrentPattern(
                    [System.Windows.Automation.TextPattern]::Pattern,[ref]$pattern)){continue}
            if($null -ne $pattern.DocumentRange.FindText($nonce,$false,$false)){
                return $true
            }
        }catch{}
    }
    return $false
}

function Assert-RunnerAllowed {
    $root=Split-Path -Parent $PSScriptRoot
    foreach($stop in @('.relay-paused','.relay-off','.relay-kill','.relay-kill-hud')){
        if(Test-Path -LiteralPath (Join-Path $root $stop)){
            throw 'OPERATOR_STOP_ACTIVE'
        }
    }
    $configPath=Join-Path $env:LOCALAPPDATA 'GPTWindowsRelayDesktop\desktop-control.json'
    $config=Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if(-not $config.armed -or $config.off -or -not $config.auto_send){
        throw 'OPERATOR_AUTO_SEND_NOT_ARMED'
    }
}


function Test-ConversationReceiptNotComposer($target,[string]$marker,[switch]$RequireFrame){
    # A chat's writable composer can itself be ControlType.Document. Never
    # mistake its own draft for an already posted conversation message.
    $nodes=$target.window.FindAll(
        [System.Windows.Automation.TreeScope]::Descendants,
        [System.Windows.Automation.Condition]::TrueCondition)
    foreach($node in $nodes){
        try{
            if($node.Current.ControlType -ne
               [System.Windows.Automation.ControlType]::Document){continue}
            if($node.Current.IsOffscreen){continue}
            if(($node.GetRuntimeId() -join ',') -ceq $target.runtimeId){continue}
            # A parent Document can aggregate an editable child. It is
            # never independent evidence of a posted conversation message.
            $cursor=$target.editor
            $ownsComposer=$false
            $id=($node.GetRuntimeId() -join ',')
            $walker=[System.Windows.Automation.TreeWalker]::RawViewWalker
            for($depth=0;$depth -lt 60 -and $null -ne $cursor;$depth++){
                if(($cursor.GetRuntimeId() -join ',') -ceq $id){
                    $ownsComposer=$true
                    break
                }
                $cursor=$walker.GetParent($cursor)
            }
            if($ownsComposer){continue}
            $t=$null
            if(-not $node.TryGetCurrentPattern(
                [System.Windows.Automation.TextPattern]::Pattern,[ref]$t)){continue}
            if($null -ne $t.DocumentRange.FindText($marker,$false,$false)){
                if(-not $RequireFrame){return $true}
                # Require a separate read-only surface, never an aggregate editor.
                $readOnly=$t.DocumentRange.GetAttributeValue([System.Windows.Automation.TextPattern]::IsReadOnlyAttribute)
                if($readOnly -isnot [bool] -or -not $readOnly){continue}
                $text=[string]$t.DocumentRange.GetText(-1)
                $expected=ConvertTo-CourierFrameComparison $script:wire
                if([string]::IsNullOrEmpty($expected)){continue}
                foreach($m in [regex]::Matches($text,'(?s)\[(?:WINDOWS_RESULT|GPT_WINDOWS_RESULT)\].*?\[/(?:WINDOWS_RESULT|GPT_WINDOWS_RESULT)\]')){
                    if($m.Value.Contains($marker) -and
                       (Get-CourierOwnedFrame $m.Value $NativeActionId $marker) -and
                       (ConvertTo-CourierFrameComparison $m.Value) -ceq $expected){return $true}
                }
            }
        }catch{if($RequireFrame){$script:receiptReadError=$_.Exception.GetType().Name}}
    }
    return $false
}

function ConvertTo-CourierFrameComparison([string]$frame){
    # Compare all lexical JSON tokens, not the editor's visual presentation.
    # Encode literal spaces and non-ASCII code units inside JSON strings.
    # Do not collapse whitespace or discard any character inside a string.
    $frame=$frame.Trim()
    $open=$null
    $close=$null
    foreach($pair in @(@('[WINDOWS_RESULT]','[/WINDOWS_RESULT]'),@('[GPT_WINDOWS_RESULT]','[/GPT_WINDOWS_RESULT]'))){
        if($frame.StartsWith($pair[0],[StringComparison]::Ordinal) -and
           $frame.EndsWith($pair[1],[StringComparison]::Ordinal) -and
           $frame.Length -gt ($pair[0].Length+$pair[1].Length)){
            $open=$pair[0];$close=$pair[1];break
        }
    }
    if($null -eq $open){return $null}
    $body=$frame.Substring($open.Length,$frame.Length-$open.Length-$close.Length)
    $tokens=New-Object System.Collections.Generic.List[string]
    $end=0
    $lex='\G(?:"(?:\\(?:u[0-9a-fA-F]{4}|["\\/bfnrt])|[^"\\\x00-\x1f])*"|[\s\u200B\uFEFF]+|[{}\[\],:]|[^"\s\u200B\uFEFF{}\[\],:]+)'
    foreach($m in [regex]::Matches($body,$lex)){
        if($m.Index -ne $end){return $null}
        $end=$m.Index+$m.Length
        $token=$m.Value
        if($token -match '^[\s\u200B\uFEFF]+$'){continue}
        if($token.StartsWith('"')){
            $token=[regex]::Replace($token,'\\(?:u[0-9a-fA-F]{4}|["\\/bfnrt])|[^\x21-\x7e]',
                [System.Text.RegularExpressions.MatchEvaluator]{
                    param($part)
                    $v=$part.Value
                    if($v.StartsWith('\')){
                        if($v -ceq '\/'){return '/'}
                        if($v -notmatch '^\\u[0-9a-fA-F]{4}$'){return $v}
                        $code=[Convert]::ToInt32($v.Substring(2),16)
                    }else{$code=[int][char]$v}
                    switch($code){
                        8  {return '\b'}
                        9  {return '\t'}
                        10 {return '\n'}
                        12 {return '\f'}
                        13 {return '\r'}
                        34 {return '\"'}
                        92 {return '\\'}
                    }
                    if($code -ge 33 -and $code -le 126){return [string][char]$code}
                    return ('\u{0:x4}' -f $code)
                })
        }
        [void]$tokens.Add($token)
    }
    if($end -ne $body.Length -or $tokens.Count -eq 0){return $null}
    return [string]::Join([string][char]31,$tokens.ToArray())
}

function ConvertTo-CourierChatTransport([string]$frame){
    # Preserve the original wire's literal spaces and Unicode. JSON's
    # embedded line breaks are already escaped; only flatten physical lines.
    # The canonical comparator is for comparison, not transport encoding.
    $comparison=ConvertTo-CourierFrameComparison $frame
    if([string]::IsNullOrEmpty($comparison)){throw 'CHAT_FRAME_COMPARISON_INVALID'}
    $transport=$frame.Trim() -replace '[\r\n]+',' '
    if((ConvertTo-CourierFrameComparison $transport) -cne $comparison){
        throw 'CHAT_FRAME_TRANSPORT_CHANGED'
    }
    return $transport
}

function Get-CourierDraftState([string]$expected,[string[]]$reads){
    $matching=0
    $conflicting=0
    foreach($body in $reads){
        if(Test-EmptyOrPlaceholder $body){continue}
        $candidate=ConvertTo-CourierFrameComparison $body
        if($null -ne $candidate -and $candidate -ceq $expected){$matching++}
        else{$conflicting++}
    }
    if($matching -gt 0 -and $conflicting -eq 0){return 'MATCH'}
    if($matching -gt 0){return 'CONFLICT'}
    if($conflicting -gt 0){return 'MISMATCH'}
    return 'NO_READ'
}

function Get-CourierSourceEvidence($target,[string]$actionId,[string]$marker){
    # Reuse the action-frame grammar used by the native scanner. A window
    # title, visible app or keyboard focus alone does not identify a chat.
    # The currently accessible conversation must contain this exact ID
    # inside a valid action frame, outside the writable composer.
    $pattern='(?m)^[ \t]*\[(?<tag>Windows_Command|WINDOWS_COMMAND|WINDOWS_ACTION|Windows_Action|GPT_WINDOWS_ACTION)\][ \t]*\r?\n(?<body>(?:(?!^[ \t]*\[/?(?:Windows_Command|WINDOWS_COMMAND|WINDOWS_ACTION|Windows_Action|GPT_WINDOWS_ACTION)\][ \t]*\r?$)[\s\S])*?)\r?\n[ \t]*\[/\k<tag>\][ \t]*(?=\r?$)'
    $nodes=$target.window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                                  [System.Windows.Automation.Condition]::TrueCondition)
    $foundSource=$false
    $foundReceipt=$false
    foreach($node in $nodes){
        try{
            if($node.Current.ControlType -ne [System.Windows.Automation.ControlType]::Document -or
               ($node.GetRuntimeId() -join ',') -ceq $target.runtimeId){continue}
            $p=$null
            if(-not $node.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern,[ref]$p)){continue}
            $range=$p.DocumentRange
            $text=[string]$range.GetText(-1)
            if($text.Contains($marker)){$foundReceipt=$true}
            else{
                try{
                    if($null -ne $range.FindText($marker,$false,$false)){$foundReceipt=$true}
                }catch{Add-CourierReadError $_}
            }
            if(-not $text.Contains($actionId)){continue}
            foreach($match in [regex]::Matches($text,$pattern)){
                if($match.Length -gt 65000){continue}
                try{
                    $action=$match.Groups['body'].Value | ConvertFrom-Json -ErrorAction Stop
                    if($action.version -eq 1 -and $action.platform -ceq 'windows' -and
                       $action.action -ceq 'EXEC' -and $action.id -ceq $actionId){
                        $foundSource=$true
                        break
                    }
                }catch{}
            }
        }catch{}
    }
    if($foundReceipt){return 'RECEIPT_PRESENT'}
    if($foundSource){return 'SOURCE_PRESENT'}
    return 'SOURCE_NOT_FOUND'
}

function Test-CourierEmptyChat($target){
    if($target.background -or -not (Test-ChatGPTSubmissionTarget $target)){return $false}
    try{
        Assert-CurrentTarget $target
        if($null -ne (Find-SendButton $target)){return $false}
        $v=$null
        $t=$null
        $observed=$false
        if($target.editor.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern,[ref]$v)){
            $observed=$true
            if(-not (Test-EmptyOrPlaceholder ([string]$v.Current.Value))){return $false}
        }
        if($target.editor.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern,[ref]$t)){
            $observed=$true
            if(-not (Test-EmptyOrPlaceholder ([string]$t.DocumentRange.GetText(-1)))){return $false}
        }
        return $observed
    }catch{return $false}
}

function Add-CourierReadError($record){
    # Metadata only: exception messages can contain arbitrary UI text.
    $e=$record.Exception
    $script:exactDraftError=($e.GetType().Name+'_'+('{0:X8}' -f $e.HResult)) -replace '[^A-Za-z0-9_]','_'
}

function Get-CourierOwnedFrame([string]$body,[string]$actionId,[string]$marker){
    # The nonce is generated by the durable outbox, not by the editor.
    # A complete valid frame for that same action/nonce proves ownership
    # without requiring two independently stale UIA providers to agree.
    $body=$body.Trim()
    $open=$null
    $close=$null
    foreach($pair in @(@('[WINDOWS_RESULT]','[/WINDOWS_RESULT]'),@('[GPT_WINDOWS_RESULT]','[/GPT_WINDOWS_RESULT]'))){
        if($body.StartsWith($pair[0],[StringComparison]::Ordinal) -and
           $body.EndsWith($pair[1],[StringComparison]::Ordinal) -and
           $body.Length -gt ($pair[0].Length+$pair[1].Length)){
            $open=$pair[0];$close=$pair[1];break
        }
    }
    if($null -eq $open){return $false}
    $json=$body.Substring($open.Length,$body.Length-$open.Length-$close.Length)
    try{
        $result=$json | ConvertFrom-Json -ErrorAction Stop
        return ($null -ne $result -and $result -isnot [array] -and
            $result.version -eq 1 -and $result.platform -ceq 'windows' -and
            $result.action -ceq 'EXEC' -and $result.id -ceq $actionId -and
            $result.native_delivery_receipt -ceq $marker)
    }catch{return $false}
}

function Get-CourierSubmissionState([string]$expected,[string[]]$reads,[string]$actionId,[string]$marker){
    # Prefer a full exact match, but a second stale/truncated UIA read
    # cannot veto a complete receipt-bound frame. No marker-only send,
    # no human draft, no partial JSON, no cross-action receipt.
    $owned=@()
    foreach($body in $reads){
        if(Test-EmptyOrPlaceholder $body){continue}
        # Exact canonical equality also accepts harmless UIA whitespace
        # outside JSON tokens, even if that provider's rendering is not
        # accepted by ConvertFrom-Json directly.
        if((ConvertTo-CourierFrameComparison $body) -ceq $expected){return 'MATCH'}
        if(Get-CourierOwnedFrame $body $actionId $marker){
            $owned+= $body
        }
    }
    if($owned.Count -eq 0){return 'NO_OWN_COMPLETE_FRAME'}
    # The frame remains parseable and belongs to this saved result.
    # Record this separately: UIA text can differ from the saved outbox.
    return 'RECEIPT_BOUND_FRAME'
}

function Read-CourierTextRangeInChunks($range){
    # UIA providers can cap a whole-document GetText call. Reconstruct the
    # same document through bounded character ranges without using clipboard,
    # keyboard shortcuts or selected text.
    $start=[System.Windows.Automation.Text.TextPatternRangeEndpoint]::Start
    $end=[System.Windows.Automation.Text.TextPatternRangeEndpoint]::End
    $unit=[System.Windows.Automation.Text.TextUnit]::Character
    $part=$range.Clone()
    $part.MoveEndpointByRange($end,$range,$start)
    $result=New-Object System.Text.StringBuilder
    for($i=0;$i -lt 512;$i++){
        $before=$part.Clone()
        [void]$part.MoveEndpointByUnit($end,$unit,2048)
        if($part.CompareEndpoints($end,$range,$end) -gt 0){
            $part.MoveEndpointByRange($end,$range,$end)
        }
        if($part.CompareEndpoints($end,$before,$end) -le 0){return $null}
        [void]$result.Append([string]$part.GetText(-1))
        if($result.Length -gt 1100000){return $null}
        if($part.CompareEndpoints($end,$range,$end) -eq 0){return $result.ToString()}
        $part.MoveEndpointByRange($start,$part,$end)
    }
    return $null
}

function Test-ExactOwnDraft($target,[string]$marker){
    $script:exactDraftState='READ_UNAVAILABLE'
    $script:exactDraftError=''
    try{
        Assert-CurrentTarget $target
        if(-not $script:wire.Contains($marker)){return $false}
        $expected=ConvertTo-CourierFrameComparison $script:wire
        if([string]::IsNullOrEmpty($expected)){return $false}
        # Inspect both fresh patterns. One complete receipt-bound frame
        # is sufficient; provider disagreement is diagnostic, not a veto.
        $reads=@()
        $v=$null
        $t=$null
        try{
            if($target.editor.TryGetCurrentPattern(
               [System.Windows.Automation.ValuePattern]::Pattern,[ref]$v) -and
               -not $v.Current.IsReadOnly){
                $reads+=([string]$v.Current.Value)
            }
        }catch{Add-CourierReadError $_}
        try{
            if($target.editor.TryGetCurrentPattern(
               [System.Windows.Automation.TextPattern]::Pattern,[ref]$t)){
                $reads+=([string]$t.DocumentRange.GetText(-1))
            }
        }catch{Add-CourierReadError $_}
        Assert-CurrentTarget $target
        $script:exactDraftState=Get-CourierSubmissionState $expected $reads $NativeActionId $marker
        if($script:exactDraftState -eq 'NO_OWN_COMPLETE_FRAME' -and $null -ne $t){
            try{
                $range=$t.DocumentRange
                # FindText can fail for the same long document whose
                # GetText was truncated. Do not require it before attempting
                # the independent bounded range reconstruction.
                $full=Read-CourierTextRangeInChunks $range
                if($null -ne $full){
                    $script:exactDraftState=Get-CourierSubmissionState $expected @($full) $NativeActionId $marker
                }
            }catch{Add-CourierReadError $_}
        }
        Assert-CurrentTarget $target
        return ($script:exactDraftState -in @('MATCH','RECEIPT_BOUND_FRAME'))
    }catch{Add-CourierReadError $_;return $false}
}

function Test-ChatAppProcessName([string]$name){
    # Any application can host an agent chat: Claude, Gemini, Grok, ChatGPT or
    # a custom API agent. Shells, terminals and plain-text editors never
    # qualify; they must not receive Enter or a Send activation. A qualifying
    # process must still pass every structural proof used by the callers:
    # an editable composer, the exact own draft, one unique Send control and
    # the originating action visible in the same conversation.
    if([string]::IsNullOrWhiteSpace($name)){return $false}
    return ($name -notmatch '^(?i:cmd|conhost|powershell|powershell_ise|pwsh|windowsterminal|wt|openconsole|mintty|bash|wsl|wslhost|notepad|notepad\+\+|wordpad)$')
}

function Test-ChatGPTSubmissionTarget($target){
    # Name kept for compatibility. Auto-send and recovery are only for a proven
    # chat composer in a chat-capable app. Other editors (including Notepad and
    # terminals) never receive Enter.
    try{
        $proc=Get-Process -Id ([int]$target.window.Current.ProcessId) -ErrorAction Stop
        if(-not (Test-ChatAppProcessName $proc.ProcessName)){return $false}
        $kind=[string]$target.editor.Current.ControlType.ProgrammaticName
        return ($kind -in @('ControlType.Edit','ControlType.Document'))
    }catch{return $false}
}

function Get-BackgroundPendingChatTarget([string]$marker){
    # A pending result is already typed and has a unique durable receipt.
    # Search only chat-capable apps, and only if the operator selected one or AUTO.
    # This never activates a window, changes focus, types, or clears a draft.
    if($script:outputPolicy.mode -ne 'auto' -and
       -not ($script:outputPolicy.mode -eq 'selected' -and
             (Test-ChatAppProcessName ([string]$script:outputPolicy.app)))){return $null}
    $root=[System.Windows.Automation.AutomationElement]::RootElement
    $windows=$root.FindAll([System.Windows.Automation.TreeScope]::Children,
                           [System.Windows.Automation.Condition]::TrueCondition)
    $matchesFound=@()
    foreach($window in $windows){
        try{
            $proc=Get-Process -Id ([int]$window.Current.ProcessId) -ErrorAction SilentlyContinue
            if($null -eq $proc -or -not (Test-ChatAppProcessName $proc.ProcessName) -or
               ($script:outputPolicy.mode -eq 'selected' -and
                $proc.ProcessName -ine [string]$script:outputPolicy.app) -or
               $window.Current.IsOffscreen){continue}
            $hwnd=[IntPtr]$window.Current.NativeWindowHandle
            if($hwnd -eq [IntPtr]::Zero){continue}
            $nodes=$window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                                   [System.Windows.Automation.Condition]::TrueCondition)
            foreach($node in $nodes){
                if(-not (Test-EligibleEditor $window $node)){continue}
                $candidate=@{window=$window;editor=$node;handle=$hwnd;
                    runtimeId=($node.GetRuntimeId() -join ',');native=$false;background=$true}
                # A failed marker search is not proof of a missing draft.
                # The full verifier also performs independent chunked reads.
                if(Test-ExactOwnDraft $candidate $marker){
                    $matchesFound+= $candidate
                }
            }
        }catch{}
    }
    if($matchesFound.Count -eq 1){return $matchesFound[0]}
    return $null
}

function Get-DraftReadMetadata([string]$kind,[string]$body,[string]$marker,[string]$expected){
    $comparison=ConvertTo-CourierFrameComparison $body
    return [ordered]@{
        provider=$kind;length=$body.Length;
        opening=($body.Contains('[WINDOWS_RESULT]') -or $body.Contains('[GPT_WINDOWS_RESULT]'));
        closing=($body.Contains('[/WINDOWS_RESULT]') -or $body.Contains('[/GPT_WINDOWS_RESULT]'));
        receipt=$body.Contains($marker);
        exact=($null -ne $comparison -and $comparison -ceq $expected);
        owned_complete=(Get-CourierOwnedFrame $body $NativeActionId $marker)
    }
}

function Inspect-PendingChatDraft([string]$marker){
    # Read-only live evidence, independent of focus, arming, selection and
    # send policy. Never print composer text, titles, tokens or payloads.
    $expected=ConvertTo-CourierFrameComparison $script:wire
    $report=@()
    $root=[System.Windows.Automation.AutomationElement]::RootElement
    $windows=$root.FindAll([System.Windows.Automation.TreeScope]::Children,
                           [System.Windows.Automation.Condition]::TrueCondition)
    foreach($window in $windows){
        try{
            $proc=Get-Process -Id ([int]$window.Current.ProcessId) -ErrorAction SilentlyContinue
            if($null -eq $proc -or -not (Test-ChatAppProcessName $proc.ProcessName)){continue}
            $hwnd=[IntPtr]$window.Current.NativeWindowHandle
            $nodes=$window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                                   [System.Windows.Automation.Condition]::TrueCondition)
            foreach($node in $nodes){
                if(-not (Test-EligibleEditor $window $node)){continue}
                $candidate=@{window=$window;editor=$node;handle=$hwnd;
                    runtimeId=($node.GetRuntimeId() -join ',');native=$false;background=$true}
                $reads=@()
                $v=$null
                $t=$null
                try{
                    if($node.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern,[ref]$v)){
                        $reads+= Get-DraftReadMetadata 'ValuePattern' ([string]$v.Current.Value) $marker $expected
                    }
                }catch{}
                try{
                    if($node.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern,[ref]$t)){
                        $range=$t.DocumentRange
                        $reads+= Get-DraftReadMetadata 'TextPattern' ([string]$range.GetText(-1)) $marker $expected
                        $full=Read-CourierTextRangeInChunks $range
                        if($null -ne $full){
                            $reads+= Get-DraftReadMetadata 'ChunkedTextPattern' $full $marker $expected
                        }
                    }
                }catch{}
                $send=Find-SendButton $candidate
                $invoke=$null
                $invokable=($null -ne $send -and $send.TryGetCurrentPattern(
                    [System.Windows.Automation.InvokePattern]::Pattern,[ref]$invoke))
                $report+= [ordered]@{
                    hwnd=$hwnd.ToInt64();foreground=([CourierForegroundInput]::GetForegroundWindow() -eq $hwnd);
                    composer_focused=[bool]$node.Current.HasKeyboardFocus;
                    send_enabled=($null -ne $send);send_invoke=$invokable;reads=$reads
                    posted_frame=(Test-ConversationReceiptNotComposer $candidate $marker -RequireFrame)
                    read_error=$script:receiptReadError
                }
            }
        }catch{}
    }
    [ordered]@{action=$NativeActionId;outbox_length=$script:wire.Length;composers=$report} |
        ConvertTo-Json -Depth 8 -Compress
}

function Invoke-ExistingDraftSubmit($target,$send){
    Assert-RunnerAllowed
    Assert-CurrentTarget $target
    # A recovered result may ONLY use ChatGPT's explicit, unique Send control.
    # Enter is not a Send-button substitute and must never create another post.
    if($null -eq $send){throw 'SUBMIT_ONLY_SEND_CONTROL_NOT_IDENTIFIED'}
    if(-not $send.Current.IsEnabled -or $send.Current.IsOffscreen){
        throw 'SUBMIT_ONLY_SEND_CONTROL_NOT_READY'
    }
    # Invoke the actual accessible control when supported, rather than
    # moving the mouse over an overlay or depending on cursor position.
    $invoke=$null
    if($send.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern,[ref]$invoke)){
        Assert-RunnerAllowed
        Assert-CurrentTarget $target
        if(-not (Test-ExactOwnDraft $target $NativeReceiptMarker)){
            throw 'SUBMIT_ONLY_DRAFT_CHANGED_BEFORE_CLICK'
        }
        $script:submitStarted=$true
        Write-Output 'SENDER_STAGE=SUBMIT_ONLY_CLICK_BEGIN'
        $invoke.Invoke()
        Write-Output 'SENDER_STAGE=SUBMIT_ONLY_CLICK_COMPLETED'
        return
    }
    # A background-owned draft can only use UIA Invoke; a physical
    # mouse click could hit an unrelated foreground application.
    if($target.background){throw 'SUBMIT_ONLY_BACKGROUND_INVOKE_UNAVAILABLE'}
    $bounds=$send.Current.BoundingRectangle
    $root=$target.window.Current.BoundingRectangle
    $x=[int][Math]::Round(($bounds.Left+$bounds.Right)/2)
    $y=[int][Math]::Round(($bounds.Top+$bounds.Bottom)/2)
    if($x -lt $root.Left -or $x -ge $root.Right -or
       $y -lt $root.Top -or $y -ge $root.Bottom){
        throw 'SUBMIT_ONLY_BUTTON_OUTSIDE_WINDOW'
    }
    $cursor=New-Object CourierForegroundInput+POINT
    if(-not [CourierForegroundInput]::GetCursorPos([ref]$cursor)){
        throw 'SUBMIT_ONLY_CURSOR_UNAVAILABLE'
    }
    Write-Output 'SENDER_STAGE=SUBMIT_ONLY_CLICK_BEGIN'
    try{
        if(-not [CourierForegroundInput]::SetCursorPos($x,$y)){
            throw 'SUBMIT_ONLY_CURSOR_MOVE_FAILED'
        }
        Assert-RunnerAllowed
        Assert-CurrentTarget $target
        if(-not (Test-ExactOwnDraft $target $NativeReceiptMarker)){
            throw 'SUBMIT_ONLY_DRAFT_CHANGED_BEFORE_CLICK'
        }
        $script:submitStarted=$true
        [CourierForegroundInput]::mouse_event([uint32]2,0,0,0,[UIntPtr]::Zero)
        Start-Sleep -Milliseconds 70
        [CourierForegroundInput]::mouse_event([uint32]4,0,0,0,[UIntPtr]::Zero)
    }finally{
        [void][CourierForegroundInput]::SetCursorPos($cursor.X,$cursor.Y)
    }
    Write-Output 'SENDER_STAGE=SUBMIT_ONLY_CLICK_COMPLETED'
}

function Recover-ExistingChatDraft($target,[string]$marker){
    # Never reconcile a receipt from the active non-ChatGPT editor.
    if(-not (Test-ChatGPTSubmissionTarget $target)){
        Write-Output 'SENDER_STAGE=SUBMIT_ONLY_NOT_NATIVE_CHAT_COMPOSER'
        Write-Output 'RESULT=FOREGROUND_NO_TARGET'
        return
    }
    # SEND_PENDING has no prior automatic Send activation. Allow fresh UIA
    # reads to settle, without delaying an already verified complete draft.
    $exact=$false
    $sawOwnMarker=$false
    for($settle=0;$settle -lt 10;$settle++){
        if(Test-ExactOwnDraft $target $marker){$exact=$true;break}
        if(Test-EditorContainsMarker $target $marker){$sawOwnMarker=$true}
        if($settle -lt 9){Start-Sleep -Milliseconds 250}
    }
    if(-not $exact){
        if(-not (Test-EditorContainsMarker $target $marker)){
            if(Test-ConversationReceiptNotComposer $target $marker){
                Write-Output 'SENDER_STAGE=SUBMIT_ONLY_ALREADY_IN_TRANSCRIPT'
                Write-Output 'RESULT=HEARTBEAT_SUBMITTED'
            }elseif($sawOwnMarker){
                Write-Output 'SENDER_STAGE=SUBMIT_ONLY_DRAFT_DISAPPEARED_UNCONFIRMED'
                Write-Output 'RESULT=HEARTBEAT_DELIVERY_UNCERTAIN_DO_NOT_RESEND'
            }else{
                # Missing draft is not permission to retype into a different
                # chat. Only the original action's conversation and an empty
                # composer can return the saved result to the normal outbox.
                if(Test-CourierEmptyChat $target){
                    $source=Get-CourierSourceEvidence $target $NativeActionId $marker
                    if($source -eq 'SOURCE_PRESENT'){
                        Write-Output 'SENDER_STAGE=SUBMIT_ONLY_RESTORE_READY'
                        Write-Output 'RESULT=CHAT_DRAFT_RESTORE_READY'
                        return
                    }
                    if($source -eq 'RECEIPT_PRESENT'){
                        Write-Output 'SENDER_STAGE=SUBMIT_ONLY_RECEIPT_PRESENT_UNCONFIRMED'
                        Write-Output 'RESULT=HEARTBEAT_DELIVERY_UNCERTAIN_DO_NOT_RESEND'
                        return
                    }
                }
                Write-Output 'SENDER_STAGE=SUBMIT_ONLY_NO_OWN_DRAFT'
                if($script:exactDraftError){Write-Output ('UIA_DRAFT_READ_ERROR='+$script:exactDraftError)}
                Write-Output 'RESULT=FOREGROUND_NO_TARGET'
            }
        }else{
            Write-Output 'SENDER_STAGE=SUBMIT_ONLY_DRAFT_NOT_EXACT'
            Write-Output ('SENDER_STAGE=SUBMIT_ONLY_DRAFT_READ_'+$script:exactDraftState)
            # No click occurred; do not consume the one actual submission.
            Write-Output 'RESULT=FOREGROUND_NO_TARGET'
        }
        return
    }
    # At most ONE actual Send-button activation for this saved result.
    # Any unconfirmed outcome stays uncertain; never auto-press Send again.
    for($attempt=1;$attempt -le 1;$attempt++){
        if(-not (Test-ExactOwnDraft $target $marker)){
            Write-Output ('SENDER_STAGE=SUBMIT_ONLY_DRAFT_READ_'+$script:exactDraftState)
            Write-Output 'RESULT=FOREGROUND_NO_TARGET'
            return
        }
        if(Test-ConversationReceiptNotComposer $target $marker){
            # Transcript may still include composer; never click if both
            # show the same receipt, because server state is ambiguous.
            Write-Output 'SENDER_STAGE=SUBMIT_ONLY_TRANSCRIPT_AMBIGUOUS'
            Write-Output 'RESULT=HEARTBEAT_DELIVERY_UNCERTAIN_DO_NOT_RESEND'
            return
        }
        $send=Find-SendButton $target
        if($null -eq $send){
            # No Send click occurred; keep SEND_PENDING and try only after
            # the application exposes one verified Send control.
            Write-Output 'SENDER_STAGE=SUBMIT_ONLY_SEND_CONTROL_NOT_IDENTIFIED'
            Write-Output 'RESULT=FOREGROUND_NO_TARGET'
            return
        }
        Write-Output ('SENDER_STAGE=SUBMIT_ONLY_DRAFT_READ_'+$script:exactDraftState)
        Write-Output ('SENDER_STAGE=SUBMIT_ONLY_ATTEMPT_'+$attempt)
        Invoke-ExistingDraftSubmit $target $send
        $draftCleared=$false
        $verificationFailed=$false
        for($tick=0;$tick -lt 45;$tick++){
            Start-Sleep -Milliseconds 200
            try{
                $draftPresent=Test-EditorContainsMarker $target $marker
                if(-not $draftPresent){
                    $draftCleared=$true
                    if(Test-ConversationReceiptNotComposer $target $marker){
                        Write-Output 'SENDER_STAGE=CONFIRMED_IN_CONVERSATION'
                        Write-Output 'RESULT=HEARTBEAT_SUBMITTED'
                        return
                    }
                    # Clearance can precede transcript hydration. Continue
                    # read-only verification, never another click.
                }
            }catch{$verificationFailed=$true}
        }
        if($draftCleared){
            Write-Output 'SENDER_STAGE=SUBMIT_ONLY_DRAFT_CLEARED_UNCONFIRMED'
        }elseif($verificationFailed){
            Write-Output 'SENDER_STAGE=SUBMIT_ONLY_VERIFICATION_UNAVAILABLE'
        }else{
            Write-Output 'SENDER_STAGE=SUBMIT_ONLY_RETRY_EXHAUSTED'
        }
    }
    Write-Output 'RESULT=HEARTBEAT_DELIVERY_UNCERTAIN_DO_NOT_RESEND'
}

function Assert-CurrentTargetForCapture($target){
    if([CourierForegroundInput]::GetForegroundWindow() -ne $target.handle){
        throw 'FOREGROUND_CHANGED'
    }
    if($target.native){
        if(-not [CourierNativeEditor]::Writable($target.handle,$target.nativeHwnd) -or
           [CourierNativeEditor]::FocusedChild($target.handle) -ne $target.nativeHwnd){
            throw 'FOCUSED_FIELD_CHANGED'
        }
    }else{
        $fresh=[System.Windows.Automation.AutomationElement]::FocusedElement
        if(-not (Test-EligibleEditor $target.window $fresh) -or
           -not $fresh.Current.HasKeyboardFocus -or
           ($fresh.GetRuntimeId() -join ',') -cne $target.runtimeId){
            throw 'FOCUSED_FIELD_CHANGED'
        }
    }
}

$script:autoFocused=$false
$inputStarted=$false
$submitStarted=$false
$script:wire=''
if($CaptureOutputTarget){
    # This path performs no typing, focusing, clicking, or journal mutation.
    # It captures only the field the operator has actually focused.
    try{
        $target=Get-ForegroundEditable -FocusedOnly
        if($null -eq $target){throw $script:targetProbe}
        Assert-CurrentTargetForCapture $target
        Get-OutputIdentity $target | ConvertTo-Json -Compress
        exit 0
    }catch{
        Write-Output ('CAPTURE_FAILED='+$_.Exception.Message)
        exit 1
    }
}
try{
    if($NativeActionId -notmatch '^[A-Za-z0-9._:-]{1,128}$' -or
       $NativeReceiptMarker -cnotmatch '^NATIVE-RECEIPT-[0-9a-f]{32}$'){
        throw 'FOREIGN_RESULT_BINDING_INVALID'
    }
    $expected=Join-Path $env:LOCALAPPDATA ('GPTWindowsRelayDesktop\outbox\'+
                                          ($NativeActionId -replace '[^A-Za-z0-9._-]','_')+'.txt')
    if([IO.Path]::GetFullPath($NativeResultPath) -ine [IO.Path]::GetFullPath($expected)){
        throw 'FOREIGN_RESULT_PATH_MISMATCH'
    }
    $raw=[IO.File]::ReadAllBytes($NativeResultPath)
    if($raw.Length -lt 30 -or $raw.Length -gt 180000){
        throw 'FOREIGN_RESULT_SIZE_INVALID'
    }
    $utf8=New-Object System.Text.UTF8Encoding($false,$true)
    $script:wire=$utf8.GetString($raw)
    $resultOpen=$null
    $resultClose=$null
    foreach($pair in @(@('[WINDOWS_RESULT]','[/WINDOWS_RESULT]'),@('[GPT_WINDOWS_RESULT]','[/GPT_WINDOWS_RESULT]'))){
        if($script:wire.StartsWith($pair[0]) -and $script:wire.TrimEnd().EndsWith($pair[1])){
            $resultOpen=$pair[0];$resultClose=$pair[1];break
        }
    }
    if($null -eq $resultOpen){throw 'FOREIGN_RESULT_FRAME_INVALID'}
    $payload=$script:wire.Substring($resultOpen.Length)
    $payload=$payload.Substring(0,$payload.LastIndexOf($resultClose)) | ConvertFrom-Json
    if($payload.id -cne $NativeActionId -or
       $payload.native_delivery_receipt -cne $NativeReceiptMarker){
        throw 'FOREIGN_RESULT_ID_RECEIPT_MISMATCH'
    }
    if($InspectPendingDraft){
        Inspect-PendingChatDraft $NativeReceiptMarker
        exit 0
    }
    Assert-RunnerAllowed
    try{
        Initialize-OutputPolicy
        if($script:outputPolicy.mode -in @('selecting','blocked')){
            $script:targetProbe='OUTPUT_SELECTION_WAITING'
            $target=$null
        }else{
            if($script:outputPolicy.mode -eq 'selected'){
                $target=Get-SelectedOutputEditable
            }else{
                $target=Get-ForegroundEditable
            }
            if($null -ne $target -and -not (Test-SelectedOutput $target)){
                $script:targetProbe='SELECTED_FIELD_NOT_FOCUSED'
                $target=$null
            }
            if($SubmitExistingOnly -and
               ($null -eq $target -or -not (Test-ChatGPTSubmissionTarget $target) -or
                -not (Test-ExactOwnDraft $target $NativeReceiptMarker))){
                $pending=Get-BackgroundPendingChatTarget $NativeReceiptMarker
                if($null -ne $pending){
                    $target=$pending
                    $script:targetProbe='BACKGROUND_OWNED_CHAT_DRAFT'
                }
            }
        }
    }catch{
        $reason=$_.Exception.Message
        $script:targetProbe=if($reason -cmatch '^[A-Z_]{3,60}$'){$reason}
                            else{'OUTPUT_TARGET_PROBE_FAILED'}
        $target=$null
    }
    if($null -eq $target){
        Write-Output ('SENDER_STAGE='+$script:targetProbe)
        Write-Output 'RESULT=FOREGROUND_NO_TARGET'
        exit 0
    }
    if($script:autoFocused){Write-Output 'SENDER_STAGE=FOREGROUND_EDITOR_AUTOFOCUSED'}
    if($target.background){Write-Output 'SENDER_STAGE=BACKGROUND_OWNED_CHAT_DRAFT'}
    else{Write-Output 'SENDER_STAGE=FOREGROUND_TEXT_FIELD_FOUND'}
    if($target.native){
        # Generic Win32 editors are text destinations only, never an
        # unverified Send/Enter target. Verify readback on the same HWND.
        if($SubmitExistingOnly){
            Write-Output 'SENDER_STAGE=SUBMIT_ONLY_NOT_CHAT_COMPOSER'
            Write-Output 'RESULT=FOREGROUND_NO_TARGET'
            exit 0
        }
        Assert-RunnerAllowed
        Assert-CurrentTarget $target
        $plain=$script:wire -replace '[\r\n]+',' '
        $before=[CourierNativeEditor]::ReadText($target.nativeHwnd)
        if($null -eq $before -or ($before.Length+$plain.Length) -gt 20000){
            Write-Output 'SENDER_STAGE=NATIVE_EDITOR_READBACK_UNAVAILABLE'
            Write-Output 'RESULT=FOREGROUND_NO_TARGET'
            exit 0
        }
        if($before.Contains($NativeReceiptMarker)){
            if($before.Contains($plain)){
                Write-Output 'RESULT=TEXT_INSERTED_VERIFIED'
                exit 0
            }
            Write-Output 'RESULT=FOREGROUND_INSERTION_UNCERTAIN_NO_RETRY'
            exit 5
        }
        $inputStarted=$true
        for($offset=0;$offset -lt $plain.Length;$offset+=2048){
            Assert-RunnerAllowed
            Assert-CurrentTarget $target
            $chunk=$plain.Substring($offset,[Math]::Min(2048,$plain.Length-$offset))
            if([CourierForegroundInput]::TypeUnicode($chunk) -ne [uint32]($chunk.Length*2)){
                throw 'FOREGROUND_PARTIAL_KEYBOARD_INPUT'
            }
        }
        for($i=0;$i -lt 20;$i++){
            Start-Sleep -Milliseconds 150
            Assert-CurrentTarget $target
            $after=[CourierNativeEditor]::ReadText($target.nativeHwnd)
            if($null -ne $after -and $after.Contains($plain)){
                Write-Output 'SENDER_STAGE=NATIVE_EDITOR_TEXT_VERIFIED'
                Write-Output 'RESULT=TEXT_INSERTED_VERIFIED'
                exit 0
            }
        }
        throw 'FOREGROUND_INSERTION_NOT_VERIFIED'
    }
    if($SubmitExistingOnly){
        Recover-ExistingChatDraft $target $NativeReceiptMarker
        exit 0
    }
    $before=Read-EditorText $target
    $sendBefore=Find-SendButton $target
    if(Test-EditorContainsMarker $target $NativeReceiptMarker){
        Write-Output 'SENDER_STAGE=RESULT_ALREADY_IN_EDIT_FIELD'
        if(Test-ChatGPTSubmissionTarget $target){
            # A restored unsent ChatGPT draft is NOT a delivered message.
            # Recovery can only submit it after a strict saved-frame check.
            Write-Output 'SENDER_STAGE=CHAT_DRAFT_PENDING_SEND'
            Write-Output 'RESULT=CHAT_SEND_PENDING'
        }else{
            Write-Output 'RESULT=TEXT_INSERTED_VERIFIED'
        }
        exit 0
    }
    # When a chat has an enabled Send control BEFORE our insertion, it
    # already contains someone else's draft. Defer without touching it.
    if($null -ne $sendBefore){
        Write-Output 'SENDER_STAGE=CHAT_EDITOR_HAS_UNRELATED_DRAFT'
        Write-Output 'RESULT=FOREGROUND_NO_TARGET'
        exit 0
    }
    $allowSubmit=Test-EmptyOrPlaceholder $before
    if($target.hasText){
        try{
            $allowSubmit=($allowSubmit -and
                         (Test-EmptyOrPlaceholder ([string]$target.text.DocumentRange.GetText(-1))))
        }catch{}
    }
    # For a named chat composer, a busy draft isn't an output target. The
    # unrelated text must not be submitted with our result.
    $isChatComposer=(([string]$target.editor.Current.Name -match
                     '(?i)ask chatgpt|ask anything|message|prompt|compose|chat') -or
                     (Test-ChatGPTSubmissionTarget $target))
    if($isChatComposer -and -not $allowSubmit){
        Write-Output 'SENDER_STAGE=CHAT_EDITOR_HAS_UNRELATED_DRAFT'
        Write-Output 'RESULT=FOREGROUND_NO_TARGET'
        exit 0
    }
    # Native ChatGPT results belong to the originating action's chat.
    # Ordinary explicitly selected output editors retain text-only routing.
    $freshChatInput=Test-ChatGPTSubmissionTarget $target
    if($freshChatInput){
        $source=Get-CourierSourceEvidence $target $NativeActionId $NativeReceiptMarker
        if($source -eq 'RECEIPT_PRESENT'){
            Write-Output 'SENDER_STAGE=CHAT_TRANSCRIPT_ALREADY_HAS_RECEIPT'
            Write-Output 'RESULT=HEARTBEAT_DELIVERY_UNCERTAIN_DO_NOT_RESEND'
            exit 5
        }
        if($source -ne 'SOURCE_PRESENT'){
            Write-Output 'SENDER_STAGE=CHAT_SOURCE_ACTION_NOT_VISIBLE'
            Write-Output 'RESULT=FOREGROUND_NO_TARGET'
            exit 0
        }
    }
    $requiredSize=if([IntPtr]::Size -eq 8){40}else{28}
    if([CourierForegroundInput]::InputSize() -ne $requiredSize){
        throw 'FOREGROUND_INPUT_STRUCT_SIZE_INVALID'
    }
    # JSON string line breaks are escaped. Flatten transport CR/LF in
    # chat composers, including rich Documents; never change the saved wire.
    $inputText=$script:wire
    if(Test-ChatGPTSubmissionTarget $target){
        $inputText=ConvertTo-CourierChatTransport $script:wire
    }
    if($isChatComposer -or [string]$target.editor.Current.ControlType.ProgrammaticName -eq 'ControlType.Edit'){
        $inputText=$inputText -replace '[\r\n]+',' '
    }
    Assert-CurrentTarget $target
    $inputStarted=$true
    # Chunk large Unicode writes while checking exact focused editor.
    for($offset=0;$offset -lt $inputText.Length;$offset+=2048){
        Assert-RunnerAllowed
        Assert-CurrentTarget $target
        $chunk=$inputText.Substring($offset,[Math]::Min(2048,$inputText.Length-$offset))
        $written=[CourierForegroundInput]::TypeUnicode($chunk)
        if($written -ne [uint32]($chunk.Length*2)){
            throw 'FOREGROUND_PARTIAL_KEYBOARD_INPUT'
        }
    }
    Write-Output 'SENDER_STAGE=FOREGROUND_INPUT_COMPLETED'
    $matched=$false
    $send=$null
    for($i=0;$i -lt 40;$i++){
        Start-Sleep -Milliseconds 150
        try{
            if($isChatComposer){
                if($freshChatInput){
                    # Fresh transaction: empty composer, exact source chat,
                    # complete input-event count, same editor and Send now
                    # enabled. Do not veto this with stale accessibility text.
                    Assert-CurrentTarget $target
                    $send=Find-SendButton $target
                    if($allowSubmit -and $null -eq $sendBefore -and $null -ne $send){
                        $matched=$true
                        Write-Output 'SENDER_STAGE=EDITOR_SEND_ENABLEMENT_VERIFIED'
                        break
                    }
                    continue
                }
                if(Test-ExactOwnDraft $target $NativeReceiptMarker){
                    $matched=$true
                    Write-Output 'SENDER_STAGE=EDITOR_TEXT_MARKER_VERIFIED'
                    if($script:exactDraftState -ceq 'MATCH'){
                        Write-Output 'SENDER_STAGE=EDITOR_EXACT_FRAME_VERIFIED'
                    }else{
                        Write-Output 'SENDER_STAGE=EDITOR_RECEIPT_BOUND_FRAME_VERIFIED'
                    }
                    break
                }
                continue
            }
            if(Test-EditorContainsMarker $target $NativeReceiptMarker){
                $matched=$true
                Write-Output 'SENDER_STAGE=EDITOR_TEXT_MARKER_VERIFIED'
                break
            }
            # Electron can render the exact typed body while returning an
            # old placeholder through UIA. A previously DISABLED Send
            # control becoming ENABLED after our own SendInput is a
            # second, event-driven indication that typing reached it.
            if($allowSubmit -and $null -eq $sendBefore){
                $send=Find-SendButton $target
                if($null -ne $send){
                    $matched=$true
                    Write-Output 'SENDER_STAGE=EDITOR_SEND_ENABLEMENT_VERIFIED'
                    break
                }
            }
        }catch{}
    }
    if(-not $matched){
        if($freshChatInput -or ($isChatComposer -and ((Test-EditorContainsMarker $target $NativeReceiptMarker) -or
                                  ($null -ne (Find-SendButton $target))))){
            Write-Output 'SENDER_STAGE=CHAT_DRAFT_WAITING_FOR_EXACT_FRAME'
            Write-Output ('SENDER_STAGE=CHAT_DRAFT_READ_'+$script:exactDraftState)
            Write-Output 'RESULT=CHAT_SEND_PENDING'
            exit 0
        }
        throw 'FOREGROUND_INSERTION_NOT_VERIFIED'
    }
    Write-Output 'SENDER_STAGE=TEXT_INSERTION_VERIFIED'
    $send=if($allowSubmit){Find-SendButton $target}else{$null}
    if($null -eq $send){
        if($isChatComposer){
            # In a known chat composer, typed != submitted. The native
            # runner schedules a SEND ONLY recovery with this same nonce.
            Write-Output 'SENDER_STAGE=CHAT_DRAFT_PENDING_SEND'
            Write-Output 'RESULT=CHAT_SEND_PENDING'
        }else{
            Write-Output 'RESULT=TEXT_INSERTED_VERIFIED'
        }
        exit 0
    }
    Assert-RunnerAllowed
    Assert-CurrentTarget $target
    # A Send is allowed only for the one complete saved message.  ChatGPT
    # must never receive a partial frame or an Enter keystroke as fallback.
    if($isChatComposer -and -not $freshChatInput){
        if(-not (Test-ExactOwnDraft $target $NativeReceiptMarker)){
            Write-Output 'SENDER_STAGE=CHAT_DRAFT_WAITING_FOR_EXACT_FRAME'
            Write-Output 'RESULT=CHAT_SEND_PENDING'
            exit 0
        }
        if(Test-ConversationReceiptNotComposer $target $NativeReceiptMarker){
            # An independently visible posted receipt makes a further
            # Send ambiguous even if the editor still shows text.
            Write-Output 'SENDER_STAGE=CHAT_TRANSCRIPT_ALREADY_HAS_RECEIPT'
            Write-Output 'RESULT=HEARTBEAT_DELIVERY_UNCERTAIN_DO_NOT_RESEND'
            exit 5
        }
    }
    # Prefer direct UIA invocation for the initial ChatGPT submission too.
    # Only one activation is allowed; never fall back after an Invoke attempt.
    $directInvoke=$null
    if((Test-ChatGPTSubmissionTarget $target) -and
       $send.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern,[ref]$directInvoke)){
        Assert-RunnerAllowed
        Assert-CurrentTarget $target
        if(-not $freshChatInput -and -not (Test-ExactOwnDraft $target $NativeReceiptMarker)){
            Write-Output 'SENDER_STAGE=CHAT_DRAFT_WAITING_FOR_EXACT_FRAME'
            Write-Output 'RESULT=CHAT_SEND_PENDING'
            exit 0
        }
        $script:submitStarted=$true
        Write-Output 'SENDER_STAGE=CLICK_BEGIN'
        Write-Output 'UIA_GUARDED_SEND_BUTTON_CLICK_BEGIN'
        $directInvoke.Invoke()
    }else{
    # Physical click fallback, only before any invocation.
    $box=$send.Current.BoundingRectangle
    $rootBox=$target.window.Current.BoundingRectangle
    $cx=[int][Math]::Round(($box.Left+$box.Right)/2)
    $cy=[int][Math]::Round(($box.Top+$box.Bottom)/2)
    if($cx -lt $rootBox.Left -or $cx -ge $rootBox.Right -or
       $cy -lt $rootBox.Top -or $cy -ge $rootBox.Bottom){
        throw 'FOREGROUND_SEND_OUTSIDE_ACTIVE_WINDOW'
    }
    $cursor=New-Object CourierForegroundInput+POINT
    if(-not [CourierForegroundInput]::GetCursorPos([ref]$cursor)){
        throw 'FOREGROUND_CURSOR_UNAVAILABLE'
    }
    try{
        if(-not [CourierForegroundInput]::SetCursorPos($cx,$cy)){
            throw 'FOREGROUND_SEND_CURSOR_FAILURE'
        }
        Assert-RunnerAllowed
        Assert-CurrentTarget $target
        if($isChatComposer -and -not $freshChatInput -and -not (Test-ExactOwnDraft $target $NativeReceiptMarker)){
            Write-Output 'SENDER_STAGE=CHAT_DRAFT_WAITING_FOR_EXACT_FRAME'
            Write-Output 'RESULT=CHAT_SEND_PENDING'
            exit 0
        }
        $script:submitStarted=$true
        Write-Output 'SENDER_STAGE=CLICK_BEGIN'
        Write-Output 'UIA_GUARDED_SEND_BUTTON_CLICK_BEGIN'
        [CourierForegroundInput]::mouse_event([uint32]2,0,0,0,[UIntPtr]::Zero)
        Start-Sleep -Milliseconds 70
        [CourierForegroundInput]::mouse_event([uint32]4,0,0,0,[UIntPtr]::Zero)
    }finally{
        [void][CourierForegroundInput]::SetCursorPos($cursor.X,$cursor.Y)
    }
    }
    Write-Output 'UIA_GUARDED_SEND_BUTTON_CLICK_COMPLETED'
    Write-Output 'SENDER_STAGE=CLICK_COMPLETED'
    $confirmed=$false
    $timer=[Diagnostics.Stopwatch]::StartNew()
    $observation='NO_SAMPLE'
    $errors=0
    $category='NONE'
    for($i=0;$i -lt 50;$i++){
        Start-Sleep -Milliseconds 200
        try{
            # Conversation documents may include an UNSENT composer.
            # Confirm the draft marker disappeared before marking submitted.
            if(Test-EditorContainsMarker $target $NativeReceiptMarker){continue}
            $observation='TRANSCRIPT_NOT_VERIFIED'
            if(Test-TranscriptMarker $target $NativeReceiptMarker){
                if($null -ne (Find-SendButton $target)){
                    $observation='SEND_STILL_VISIBLE'
                    continue
                }
                $observation='CONFIRMED'
                $confirmed=$true
                break
            }
        }catch{
            $errors++
            $category=$_.Exception.GetType().Name
            $observation='READ_EXCEPTION'
        }
    }
    Write-Output ("POST_CLICK=$observation,$errors,$category,"+$timer.ElapsedMilliseconds)
    if($confirmed){
        Write-Output 'SENDER_STAGE=CONFIRMED_IN_CONVERSATION'
        Write-Output 'RESULT=HEARTBEAT_SUBMITTED'
        exit 0
    }
    Write-Output 'RESULT=HEARTBEAT_DELIVERY_UNCERTAIN_DO_NOT_RESEND'
    exit 5
}catch{
    $reason=$_.Exception.Message
    if($reason -notmatch '^[A-Z0-9_]{3,90}$'){$reason='FOREGROUND_UNCLASSIFIED_ERROR'}
    Write-Output ('HEARTBEAT_ERROR='+$reason)
    if($submitStarted){
        Write-Output 'RESULT=HEARTBEAT_DELIVERY_UNCERTAIN_DO_NOT_RESEND'
        exit 5
    }
    if(-not $inputStarted){
        # These failures occur before ANY mouse-down, so a later attempt
        # may still click this same verified draft without risking a retry
        # of a click that might already have reached ChatGPT.
        if($SubmitExistingOnly -and $reason -in @(
            'SUBMIT_ONLY_SEND_CONTROL_NOT_IDENTIFIED',
            'SUBMIT_ONLY_SEND_CONTROL_NOT_READY',
            'SUBMIT_ONLY_BACKGROUND_INVOKE_UNAVAILABLE',
            'SUBMIT_ONLY_BUTTON_OUTSIDE_WINDOW',
            'SUBMIT_ONLY_CURSOR_UNAVAILABLE',
            'SUBMIT_ONLY_CURSOR_MOVE_FAILED',
            'SUBMIT_ONLY_DRAFT_CHANGED_BEFORE_CLICK')){
            Write-Output 'SENDER_STAGE=SUBMIT_ONLY_NO_CLICK_CONFIRMED'
            Write-Output 'RESULT=FOREGROUND_NO_TARGET'
            exit 0
        }
        if($reason -in @('FOREGROUND_TARGET_CHANGED_DURING_INPUT',
                        'OUTPUT_SELECTION_CHANGED',
                        'FOCUSED_EDITOR_CHANGED_DURING_INPUT',
                        'OPERATOR_AUTO_SEND_NOT_ARMED',
                        'OPERATOR_STOP_ACTIVE')){
            Write-Output 'RESULT=FOREGROUND_NO_TARGET'
            exit 0
        }
        Write-Output 'RESULT=HEARTBEAT_FAILED_NO_CONFIRMED_DELIVERY'
        exit 1
    }
    # No activation began. Only a complete matching chat draft may enter send-only recovery.
    if($isChatComposer -and -not $SubmitExistingOnly -and -not $submitStarted){
        try{
            if((Test-ChatGPTSubmissionTarget $target) -and
               (Test-ExactOwnDraft $target $NativeReceiptMarker) -and
               $script:exactDraftState -ceq 'MATCH'){
                Write-Output 'SENDER_STAGE=VERIFIED_DRAFT_BEFORE_CLICK'
                Write-Output 'RESULT=CHAT_SEND_PENDING'
                exit 0
            }
        }catch{}
    }
    # Input may be partially visible; never automatically replay this frame.
    Write-Output 'RESULT=FOREGROUND_INSERTION_UNCERTAIN_NO_RETRY'
    exit 5
}
