# Generic Win32 Edit/RichEdit fallback for providers that expose UIA Pane only.
# This module is loaded by Send-Foreground-TextResult.ps1 after CourierForegroundInput.
# Never writes text by WM_SETTEXT; no app name, URL, chat content or blind Enter.
Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;

public static class CourierNativeEditor {
    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)]
    public struct GUITHREADINFO {
        public uint cbSize, flags;
        public IntPtr hwndActive, hwndFocus, hwndCapture, hwndMenuOwner, hwndMoveSize, hwndCaret;
        public RECT rcCaret;
    }
    public delegate bool EnumChildCallback(IntPtr hwnd, IntPtr parameter);
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr root, EnumChildCallback callback, IntPtr arg);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassNameW(IntPtr hwnd, StringBuilder name, int size);
    [DllImport("user32.dll")] static extern bool IsWindow(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr hwnd, out RECT rect);
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr hwnd, uint flags);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd, out uint pid);
    [DllImport("user32.dll")] static extern bool GetGUIThreadInfo(uint thread, ref GUITHREADINFO info);
    [DllImport("user32.dll", EntryPoint="GetWindowLongW", SetLastError=true)] static extern int GetWindowLong(IntPtr hwnd, int offset);
    [DllImport("user32.dll", EntryPoint="SendMessageTimeoutW", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern IntPtr SendNumber(IntPtr hwnd, uint msg, IntPtr wparam, IntPtr lparam,
                                    uint flags, uint timeoutMs, out IntPtr result);
    [DllImport("user32.dll", EntryPoint="SendMessageTimeoutW", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern IntPtr SendString(IntPtr hwnd, uint msg, IntPtr wparam, StringBuilder lparam,
                                    uint flags, uint timeoutMs, out IntPtr result);

    public static string ClassName(IntPtr hwnd) {
        StringBuilder name=new StringBuilder(140);
        return GetClassNameW(hwnd,name,name.Capacity)>0 ? name.ToString() : "";
    }
    public static bool ScintillaClass(IntPtr hwnd) {
        // Scintilla/Notepad++ is an actual native editor HWND, not generic Pane.
        return ClassName(hwnd).Equals("Scintilla",StringComparison.OrdinalIgnoreCase);
    }
    public static bool EditorClass(IntPtr hwnd) {
        string kind=ClassName(hwnd);
        return kind.Equals("Edit",StringComparison.OrdinalIgnoreCase)
            || kind.StartsWith("WindowsForms10.EDIT.",StringComparison.OrdinalIgnoreCase)
            || Regex.IsMatch(kind,@"^RichEdit(?:20[AW]|50W|[0-9]+[AW]?)$",RegexOptions.IgnoreCase)
            || kind.StartsWith("WindowsForms10.RichEdit.",StringComparison.OrdinalIgnoreCase)
            || ScintillaClass(hwnd);
    }
    public static bool ButtonClass(IntPtr hwnd) {
        string kind=ClassName(hwnd);
        return kind.Equals("Button",StringComparison.OrdinalIgnoreCase)
            || kind.StartsWith("WindowsForms10.BUTTON.",StringComparison.OrdinalIgnoreCase);
    }
    public static bool StaticClass(IntPtr hwnd) {
        string kind=ClassName(hwnd);
        return kind.Equals("Static",StringComparison.OrdinalIgnoreCase)
            || kind.StartsWith("WindowsForms10.STATIC.",StringComparison.OrdinalIgnoreCase);
    }
    public static bool ChildOfRoot(IntPtr root, IntPtr child) {
        if(root==IntPtr.Zero || child==IntPtr.Zero || !IsWindow(root) || !IsWindow(child)) return false;
        if(GetAncestor(child,2)!=root) return false; // GA_ROOT, not an unrelated window
        uint parentPid,childPid;
        GetWindowThreadProcessId(root,out parentPid);
        GetWindowThreadProcessId(child,out childPid);
        return parentPid!=0 && parentPid==childPid;
    }
    public static bool VisibleControl(IntPtr root, IntPtr child) {
        if(!ChildOfRoot(root,child) || !IsWindowVisible(child) || !IsWindowEnabled(child)) return false;
        RECT a,b;
        if(!GetWindowRect(child,out a) || !GetWindowRect(root,out b)) return false;
        return a.Right>a.Left+7 && a.Bottom>a.Top+7 && a.Left>=b.Left && a.Top>=b.Top
            && a.Right<=b.Right && a.Bottom<=b.Bottom;
    }
    public static bool Writable(IntPtr root, IntPtr child) {
        if(!VisibleControl(root,child) || !EditorClass(child)) return false;
        if(ScintillaClass(child)) {
            // SCI_GETREADONLY (2140). Scintilla does not use ES_READONLY.
            IntPtr flag;
            return SendNumber(child,2140,IntPtr.Zero,IntPtr.Zero,2,350,out flag)!=IntPtr.Zero
                && flag==IntPtr.Zero;
        }
        int style=GetWindowLong(child,-16); // GWL_STYLE
        return (style & 0x20)==0 && (style & 0x800)==0; // ES_PASSWORD and ES_READONLY
    }
    public static IntPtr FocusedChild(IntPtr root) {
        if(!IsWindow(root)) return IntPtr.Zero;
        uint pid;
        uint thread=GetWindowThreadProcessId(root,out pid);
        if(thread==0) return IntPtr.Zero;
        GUITHREADINFO state=new GUITHREADINFO();
        state.cbSize=(uint)Marshal.SizeOf(typeof(GUITHREADINFO));
        if(!GetGUIThreadInfo(thread,ref state)) return IntPtr.Zero;
        return ChildOfRoot(root,state.hwndFocus) ? state.hwndFocus : IntPtr.Zero;
    }
    public static IntPtr[] Children(IntPtr root, string kind) {
        List<IntPtr> matches=new List<IntPtr>();
        if(!IsWindow(root)) return matches.ToArray();
        int seen=0;
        bool truncated=false;
        EnumChildCallback callback=delegate(IntPtr child,IntPtr arg) {
            if(++seen>256){truncated=true;return false;}
            bool eligible=kind=="EDIT" ? Writable(root,child)
                        : kind=="BUTTON" ? VisibleControl(root,child) && ButtonClass(child)
                        : kind=="STATIC" ? VisibleControl(root,child) && StaticClass(child)
                        : false;
            if(eligible) matches.Add(child);
            return true;
        };
        EnumChildWindows(root,callback,IntPtr.Zero);
        return truncated ? new IntPtr[0] : matches.ToArray();
    }
    public static RECT Bounds(IntPtr hwnd) {
        RECT bounds;
        if(!GetWindowRect(hwnd,out bounds)) throw new InvalidOperationException("NATIVE_RECT_UNAVAILABLE");
        return bounds;
    }
    // Read-only native messages. Null means inaccessible or timed out.
    public static string ReadText(IntPtr hwnd) {
        if(!IsWindow(hwnd)) return null;
        IntPtr length;
        if(SendNumber(hwnd,14,IntPtr.Zero,IntPtr.Zero,2,350,out length)==IntPtr.Zero) return null; // WM_GETTEXTLENGTH
        long n=length.ToInt64();
        if(n<0 || n>20000) return null;
        StringBuilder text=new StringBuilder((int)n+2);
        IntPtr written;
        if(SendString(hwnd,13,(IntPtr)text.Capacity,text,2,350,out written)==IntPtr.Zero) return null; // WM_GETTEXT
        // ScintillaWin supports cross-process WM_GETTEXT (Unicode), unlike
        // SCI_GETTEXT which would dereference an unsafe remote pointer.
        if(ScintillaClass(hwnd) && written.ToInt64()!=n) return null;
        return text.ToString();
    }
}
'@

function Focus-CourierNativeEditor([IntPtr]$root,[IntPtr]$editor){
    if([CourierForegroundInput]::GetForegroundWindow() -ne $root){return $false}
    if(-not [CourierNativeEditor]::Writable($root,$editor)){return $false}
    $bounds=[CourierNativeEditor]::Bounds($editor)
    $x=[int][Math]::Round(($bounds.Left+$bounds.Right)/2)
    $y=[int][Math]::Round(($bounds.Top+$bounds.Bottom)/2)
    $cursor=New-Object CourierForegroundInput+POINT
    if(-not [CourierForegroundInput]::GetCursorPos([ref]$cursor)){return $false}
    try{
        if(-not [CourierForegroundInput]::SetCursorPos($x,$y)){return $false}
        [CourierForegroundInput]::mouse_event([uint32]2,0,0,0,[UIntPtr]::Zero)
        Start-Sleep -Milliseconds 45
        [CourierForegroundInput]::mouse_event([uint32]4,0,0,0,[UIntPtr]::Zero)
    }finally{
        [void][CourierForegroundInput]::SetCursorPos($cursor.X,$cursor.Y)
    }
    Start-Sleep -Milliseconds 120
    return ([CourierForegroundInput]::GetForegroundWindow() -eq $root -and
            [CourierNativeEditor]::FocusedChild($root) -eq $editor)
}

function Resolve-CourierNativeEditor($window,[IntPtr]$root,[switch]$FocusedOnly){
    if([CourierForegroundInput]::GetForegroundWindow() -ne $root){return $null}
    $candidates=@([CourierNativeEditor]::Children($root,'EDIT'))
    if($candidates.Count -eq 0){return $null}
    $focused=[CourierNativeEditor]::FocusedChild($root)
    $matching=@($candidates | Where-Object {$_ -eq $focused})
    if($matching.Count -eq 1){$editor=[IntPtr]$matching[0]}
    elseif($FocusedOnly){return $null} # Prefer already-focused HWND; do not steal UIA focus.
    elseif($candidates.Count -eq 1){
        $editor=[IntPtr]$candidates[0]
        if(-not (Focus-CourierNativeEditor $root $editor)){return $null}
        $script:autoFocused=$true
    }else{return $null} # Never guess between multiple editors.
    if(-not [CourierNativeEditor]::Writable($root,$editor) -or
       [CourierNativeEditor]::FocusedChild($root) -ne $editor){return $null}
    $script:targetProbe=if([CourierNativeEditor]::ScintillaClass($editor)){
        'NATIVE_SCINTILLA_VERIFIED'
    }else{'NATIVE_EDIT_VERIFIED'}
    return @{window=$window;editor=$null;handle=$root;native=$true;
             nativeHwnd=$editor;runtimeId='native';hasValue=$false;hasText=$false}
}

function Find-CourierNativeSendButton($target){
    $matching=New-Object System.Collections.ArrayList
    foreach($child in [CourierNativeEditor]::Children($target.handle,'BUTTON')){
        $label=[CourierNativeEditor]::ReadText($child)
        if($null -eq $label){continue}
        if($label.Trim() -match '^(?i:send(?: a)?(?: message| prompt| reply| now)?|submit(?: message)?|post message)$'){
            [void]$matching.Add($child)
        }
    }
    if($matching.Count -ne 1){return $null}
    $handle=[IntPtr]$matching[0]
    $bounds=[CourierNativeEditor]::Bounds($handle)
    return [pscustomobject]@{
        nativeHwnd=$handle
        Current=[pscustomobject]@{
            IsEnabled=$true;IsOffscreen=$false
            BoundingRectangle=[pscustomobject]@{
                Left=$bounds.Left;Top=$bounds.Top;Right=$bounds.Right;Bottom=$bounds.Bottom
            }
        }
    }
}

function Test-CourierNativePostedReceipt($target){
    # Independent STATIC label, never the editor, must equal our entire payload.
    foreach($child in [CourierNativeEditor]::Children($target.handle,'STATIC')){
        $value=[CourierNativeEditor]::ReadText($child)
        if($null -ne $value -and (Test-PlainOwnText $value)){return $true}
    }
    return $false
}

function Assert-CourierNativeSendButton($target,$send){
    if(-not $target.native){return}
    $current=Find-CourierNativeSendButton $target
    if($null -eq $send -or $null -eq $current -or
       $current.nativeHwnd -ne $send.nativeHwnd){
        throw 'NATIVE_SEND_CONTROL_CHANGED'
    }
}
