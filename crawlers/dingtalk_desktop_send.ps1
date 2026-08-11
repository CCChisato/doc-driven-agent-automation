param(
    [Parameter(Mandatory = $true)][string]$ImagePath,
    [Parameter(Mandatory = $true)][string]$Group,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

function Write-Result([hashtable]$Result, [int]$ExitCode) {
    $Result | ConvertTo-Json -Compress -Depth 4
    exit $ExitCode
}

try {
    if (-not (Test-Path -LiteralPath $ImagePath -PathType Leaf)) {
        throw "Screenshot does not exist: $ImagePath"
    }

    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class DingTalkWindow {
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
}
'@

    $windows = Get-Process -Name DingTalk -ErrorAction SilentlyContinue |
        Where-Object { $_.MainWindowHandle -ne 0 }
    if (-not $windows) {
        throw 'No interactive DingTalk main window was found. Open DingTalk in this logged-in desktop session and keep the PC unlocked.'
    }
    $window = $windows | Select-Object -First 1
    [DingTalkWindow]::ShowWindow($window.MainWindowHandle, 9) | Out-Null
    [DingTalkWindow]::SetForegroundWindow($window.MainWindowHandle) | Out-Null
    Start-Sleep -Milliseconds 800

    if ($DryRun) {
        Write-Result @{ ok = $true; dry_run = $true; group = $Group; pid = $window.Id } 0
    }

    # DingTalk's global search is keyboard-addressable. Paste preserves Chinese group names.
    [System.Windows.Forms.SendKeys]::SendWait('^k')
    Start-Sleep -Milliseconds 400
    [System.Windows.Forms.Clipboard]::SetText($Group)
    [System.Windows.Forms.SendKeys]::SendWait('^v')
    Start-Sleep -Seconds 2
    [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
    Start-Sleep -Seconds 2

    $image = [System.Drawing.Image]::FromFile((Resolve-Path -LiteralPath $ImagePath))
    try {
        [System.Windows.Forms.Clipboard]::SetImage($image)
        [System.Windows.Forms.SendKeys]::SendWait('^v')
        Start-Sleep -Seconds 2
        [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
    }
    finally {
        $image.Dispose()
    }
    Write-Result @{ ok = $true; group = $Group; image = (Resolve-Path -LiteralPath $ImagePath).Path; mode = 'desktop-ui' } 0
}
catch {
    Write-Result @{ ok = $false; error = $_.Exception.Message } 1
}
