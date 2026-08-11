param(
    [Parameter(Mandatory = $true)][string]$WorkbookPath,
    [Parameter(Mandatory = $true)][string]$OutputPath,
    [int]$StartupTimeoutSeconds = 45
)

$ErrorActionPreference = 'Stop'

function Write-Result([hashtable]$Result, [int]$ExitCode) {
    $Result | ConvertTo-Json -Compress -Depth 4
    exit $ExitCode
}

try {
    if (-not (Test-Path -LiteralPath $WorkbookPath -PathType Leaf)) {
        throw "Workbook does not exist: $WorkbookPath"
    }

    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class WorkbookWindow {
    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
}
'@

    $workbook = (Resolve-Path -LiteralPath $WorkbookPath).Path
    $output = [System.IO.Path]::GetFullPath($OutputPath)
    [System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($output)) | Out-Null
    $name = [System.IO.Path]::GetFileNameWithoutExtension($workbook)
    $startedAt = Get-Date

    try {
        Start-Process -FilePath $workbook -ErrorAction Stop | Out-Null
    }
    catch {
        throw "Unable to open .xlsx with the Windows default application. Install and associate Excel or WPS: $($_.Exception.Message)"
    }

    $deadline = (Get-Date).AddSeconds($StartupTimeoutSeconds)
    $window = $null
    while ((Get-Date) -lt $deadline) {
        $window = Get-Process -ErrorAction SilentlyContinue |
            Where-Object {
                $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -like "*$name*"
            } |
            Sort-Object StartTime -Descending |
            Select-Object -First 1
        if ($window) { break }
        Start-Sleep -Milliseconds 500
    }
    if (-not $window) {
        throw "No interactive workbook window was found. Confirm the default spreadsheet application can open $name in this unlocked desktop session."
    }

    [WorkbookWindow]::ShowWindow($window.MainWindowHandle, 9) | Out-Null
    [WorkbookWindow]::SetForegroundWindow($window.MainWindowHandle) | Out-Null
    Start-Sleep -Seconds 4

    # Spreadsheet applications recalculate on open. Request an additional
    # calculation, then move to the first worksheet and its upper-left cell.
    [System.Windows.Forms.SendKeys]::SendWait('{F9}')
    Start-Sleep -Seconds 2
    for ($index = 0; $index -lt 20; $index++) {
        [System.Windows.Forms.SendKeys]::SendWait('^{PGUP}')
    }
    [System.Windows.Forms.SendKeys]::SendWait('^{HOME}')
    Start-Sleep -Seconds 1
    [System.Windows.Forms.SendKeys]::SendWait('^s')
    Start-Sleep -Seconds 2

    $rect = New-Object WorkbookWindow+RECT
    if (-not [WorkbookWindow]::GetWindowRect($window.MainWindowHandle, [ref]$rect)) {
        throw 'Unable to read workbook window dimensions.'
    }
    $width = $rect.Right - $rect.Left
    $height = $rect.Bottom - $rect.Top
    if ($width -le 0 -or $height -le 0) {
        throw "Workbook window dimensions are invalid: ${width}x${height}"
    }
    $bitmap = New-Object System.Drawing.Bitmap $width, $height
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.CopyFromScreen($rect.Left, $rect.Top, 0, 0, $bitmap.Size)
        $bitmap.Save($output, [System.Drawing.Imaging.ImageFormat]::Png)
    }
    finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
    Write-Result @{ ok = $true; workbook = $workbook; screenshot = $output; pid = $window.Id; mode = 'desktop-first-sheet' } 0
}
catch {
    Write-Result @{ ok = $false; error = $_.Exception.Message } 1
}
