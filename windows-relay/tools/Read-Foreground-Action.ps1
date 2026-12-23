# PCE21 manual FORCE READ capture: READ-ONLY UIA against the selected foreground HWND.
# Returns one bounded JSON receipt; never types, clicks, submits, executes, or scans unattended.
[CmdletBinding()]
param([Parameter(Mandatory=$true)][long]$ExpectedHwnd)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class CourierForceReadWindow {
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
}
'@
function Emit-ForceRead($status,$reason,$packet) {
    $result = @{status=$status;reason=$reason}
    if ($null -ne $packet) {
        $bytes=[Text.Encoding]::UTF8.GetBytes([string]$packet)
        $result.packet_b64=[Convert]::ToBase64String($bytes)
    }
    ConvertTo-Json -InputObject $result -Compress -Depth 3
}
function Pick-CompleteAction([string]$text) {
    $bestEnd=-1
    $best=$null
    foreach($tag in @('Windows_Command','WINDOWS_COMMAND','WINDOWS_ACTION','Windows_Action','GPT_WINDOWS_ACTION')){
        $open='['+$tag+']'
        $close='[/'+$tag+']'
        $end=$text.LastIndexOf($close,[StringComparison]::Ordinal)
        if($end -le $bestEnd){continue}
        $start=$text.LastIndexOf($open,$end,[StringComparison]::Ordinal)
        if($start -ge 0 -and ($end+$close.Length-$start) -le 50000){
            $bestEnd=$end
            $best=$text.Substring($start,$end+$close.Length-$start)
        }
    }
    return $best
}
try {
    $hwnd=[IntPtr]$ExpectedHwnd
    if($hwnd -eq [IntPtr]::Zero -or
       [CourierForceReadWindow]::GetForegroundWindow() -ne $hwnd) {
        Emit-ForceRead 'NO_PACKET' 'FOREGROUND_WINDOW_CHANGED' $null
        exit 0
    }
    # Native WinForms EDIT controls can expose their contents through WM_GETTEXT
    # even when the UIA provider hides ValuePattern / TextPattern. Reuse the
    # already-qualified CourierNativeEditor read-only fallback. Never set focus,
    # type into a control, use the clipboard, or transmit window text except
    # inside the single complete tagged action requested by this click.
    $nativeScanned=0
    $nativeRead=0
    $nativeSource=Join-Path $PSScriptRoot 'Courier-NativeEditor.ps1'
    if(Test-Path -LiteralPath $nativeSource -PathType Leaf){
        try {
            . $nativeSource
            foreach($child in @([CourierNativeEditor]::Children($hwnd,'EDIT'))){
                if([CourierForceReadWindow]::GetForegroundWindow() -ne $hwnd){
                    Emit-ForceRead 'NO_PACKET' 'FOREGROUND_WINDOW_CHANGED' $null
                    exit 0
                }
                $nativeScanned++
                $nativeText=[CourierNativeEditor]::ReadText([IntPtr]$child)
                if($null -eq $nativeText){continue}
                $nativeRead++
                $nativePacket=Pick-CompleteAction ([string]$nativeText)
                if($null -ne $nativePacket){
                    if([CourierForceReadWindow]::GetForegroundWindow() -ne $hwnd){
                        Emit-ForceRead 'NO_PACKET' 'FOREGROUND_WINDOW_CHANGED' $null
                        exit 0
                    }
                    Emit-ForceRead 'FOUND' 'NATIVE_EDIT_WM_GETTEXT' $nativePacket
                    exit 0
                }
            }
        }catch{
            # A missing/unsupported native provider is not the end of the read;
            # UIA stays available to browser/WebView text and document controls.
        }
    }
    $root=[System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
    if($null -eq $root) {
        Emit-ForceRead 'NO_PACKET' 'UIA_WINDOW_UNAVAILABLE' $null
        exit 0
    }
    $windowBounds=$root.Current.BoundingRectangle
    $nodes=$root.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                         [System.Windows.Automation.Condition]::TrueCondition)
    $textParts=New-Object 'System.Collections.Generic.List[string]'
    $richParts=New-Object 'System.Collections.Generic.List[string]'
    $visited=[Math]::Min($nodes.Count,4000)
    for($i=0;$i -lt $visited;$i++) {
        if([CourierForceReadWindow]::GetForegroundWindow() -ne $hwnd){
            Emit-ForceRead 'NO_PACKET' 'FOREGROUND_WINDOW_CHANGED' $null
            exit 0
        }
        $node=$nodes[$i]
        try {
            if($node.Current.IsOffscreen -or -not $node.Current.IsEnabled -or
               $node.Current.IsPassword) {continue}
            $bounds=$node.Current.BoundingRectangle
            if($bounds.Width -le 0 -or $bounds.Height -le 0 -or
               -not $bounds.IntersectsWith($windowBounds)){continue}
            $role=[string]$node.Current.ControlType.ProgrammaticName
            if($role -notin @('ControlType.Text','ControlType.Edit','ControlType.Document')){continue}
            $name=[string]$node.Current.Name
            if($role -eq 'ControlType.Text' -and $name.Length -gt 0 -and
               $name.Length -le 50000) {
                $textParts.Add($name)
            }
            if($role -in @('ControlType.Edit','ControlType.Document')) {
                $pattern=$null
                $body=''
                if($node.TryGetCurrentPattern(
                    [System.Windows.Automation.TextPattern]::Pattern,[ref]$pattern)){
                    $body=[string]$pattern.DocumentRange.GetText(-1)
                } elseif($node.TryGetCurrentPattern(
                    [System.Windows.Automation.ValuePattern]::Pattern,[ref]$pattern)){
                    $body=[string]$pattern.Current.Value
                }else{$body=$name}
                if($body.Length -gt 0 -and $body.Length -le 300000){$richParts.Add($body)}
            }
        }catch{continue}
    }
    # Prefer on-screen text nodes before any entire Document TextPattern, which
    # can include nonvisible historical turns. Do not read the whole desktop.
    $packet=Pick-CompleteAction ($textParts -join "`n")
    if($null -eq $packet){
        for($i=$richParts.Count-1;$i -ge 0;$i--){
            $packet=Pick-CompleteAction $richParts[$i]
            if($null -ne $packet){break}
        }
    }
    if([CourierForceReadWindow]::GetForegroundWindow() -ne $hwnd){
        Emit-ForceRead 'NO_PACKET' 'FOREGROUND_WINDOW_CHANGED' $null
        exit 0
    }
    if($null -eq $packet) {
        Emit-ForceRead 'NO_PACKET' ('VISIBLE_ACTION_PACKET_NOT_FOUND_NATIVE_'+$nativeScanned+'_'+$nativeRead+'_UIA_'+$visited) $null
        exit 0
    }
    Emit-ForceRead 'FOUND' 'EXACT_ACTION_PACKET' $packet
} catch {
    # Do not echo user content or untrusted window text into diagnostics.
    Emit-ForceRead 'NO_PACKET' ('UIA_'+$_.Exception.GetType().Name.ToUpperInvariant()) $null
}
