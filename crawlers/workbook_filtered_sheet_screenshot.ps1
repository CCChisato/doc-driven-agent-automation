param(
    [Parameter(Mandatory = $true)]
    [string]$WorkbookPath,

    [Parameter(Mandatory = $true)]
    [string]$OutputPath,

    [string]$SheetName = "报表"
)

$ErrorActionPreference = "Stop"

$xlUp = -4162
$xlScreen = 1
$xlPicture = -4147
$xlNone = -4142
$xlCalculationAutomatic = -4105
# Keep the status value independent of Windows PowerShell's legacy source-file
# encoding.  A UTF-8 literal without BOM can otherwise become mojibake and hide
# every product row as if it were "下柜".
$upperShelfStatus = [string][char]0x4E0A + [char]0x67DC

function Write-Result([bool]$Ok, [string]$ErrorText, [hashtable]$Extra) {
    $result = @{ ok = $Ok }
    if ($ErrorText) {
        $result.error = $ErrorText
    }
    if ($Extra) {
        foreach ($key in $Extra.Keys) {
            $result[$key] = $Extra[$key]
        }
    }
    $result | ConvertTo-Json -Compress
}
function Get-CellText($Worksheet, [int]$Row, [int]$Column) {
    $value = $Worksheet.Cells.Item($Row, $Column).Value2
    if ($null -eq $value) {
        return ""
    }
    return ([string]$value).Trim()
}

$excel = $null
$sourceWorkbook = $null
$renderWorkbook = $null
$chartObject = $null
$tempWorkbookPath = $null
$stagingOutputPath = $null

try {
    $sourcePath = [System.IO.Path]::GetFullPath($WorkbookPath)
    $finalOutputPath = [System.IO.Path]::GetFullPath($OutputPath)
    if (-not (Test-Path -LiteralPath $sourcePath -PathType Leaf)) {
        throw "Workbook does not exist: $sourcePath"
    }

    $outputDirectory = Split-Path -Parent $finalOutputPath
    [System.IO.Directory]::CreateDirectory($outputDirectory) | Out-Null
    $tempDirectory = Join-Path $outputDirectory ".render_tmp"
    [System.IO.Directory]::CreateDirectory($tempDirectory) | Out-Null
    $token = [guid]::NewGuid().ToString("N")
    $tempWorkbookPath = Join-Path $tempDirectory ("report_render_" + $token + ".xlsx")
    $stagingOutputPath = Join-Path $tempDirectory ("report_render_" + $token + ".png")

    # WPS Spreadsheet evaluates XLOOKUP; the installed Excel 2007 engine does not.
    # Do not fall back to Excel.Application, because that would silently hide valid rows.
    $excel = New-Object -ComObject ket.Application
    # WPS only renders CopyPicture reliably when its application window is visible.
    $excel.Visible = $true
    $excel.DisplayAlerts = $false
    $excel.ScreenUpdating = $false
    $excel.Calculation = $xlCalculationAutomatic

    # Persist formula values in the official workbook before making a disposable render copy.
    $sourceWorkbook = $excel.Workbooks.Open($sourcePath, 0, $false)
    $excel.CalculateFullRebuild() | Out-Null
    $sourceWorkbook.Save() | Out-Null
    $sourceWorkbook.Close($true) | Out-Null
    $sourceWorkbook = $null

    Copy-Item -LiteralPath $sourcePath -Destination $tempWorkbookPath -Force
    $renderWorkbook = $excel.Workbooks.Open($tempWorkbookPath, 0, $false)
    try {
        $worksheet = $renderWorkbook.Worksheets.Item($SheetName)
    } catch {
        $worksheet = $renderWorkbook.Worksheets.Item(1)
    }

    $lastRow = $worksheet.Cells.Item($worksheet.Rows.Count, 12).End($xlUp).Row
    $firstDataRow = $null
    for ($row = 1; $row -le $lastRow; $row++) {
        if ((Get-CellText $worksheet $row 12).Length -gt 0) {
            $firstDataRow = $row
            break
        }
    }
    if ($null -eq $firstDataRow) {
        throw "Column L contains no visible values; cannot determine report rows."
    }

    $hiddenRows = 0
    # The first non-empty L cell starts the product area. It remains visible,
    # while later product rows must explicitly be marked as 上柜.
    $visibleProductRows = @($firstDataRow)
    for ($row = $firstDataRow + 1; $row -le $lastRow; $row++) {
        $status = Get-CellText $worksheet $row 12
        if ($status -eq $upperShelfStatus) {
            $visibleProductRows += $row
        } else {
            $worksheet.Rows.Item($row).Hidden = $true
            $hiddenRows++
        }
    }
    if ($visibleProductRows.Count -le 1 -and (Get-CellText $worksheet $firstDataRow 12) -ne $upperShelfStatus) {
        throw "No 上柜 rows were found in column L; refusing to export a header-only screenshot."
    }

    # Column L is only the temporary render filter/status marker. Keep enough
    # room for 上柜 while removing its template-width blank area from the PNG.
    $worksheet.Columns.Item(12).ColumnWidth = 5
    $exportRange = $worksheet.Range("A1", "L$lastRow")
    $excel.ScreenUpdating = $true
    $exportRange.CopyPicture($xlScreen, $xlPicture)
    Start-Sleep -Milliseconds 300

    $chartObject = $worksheet.ChartObjects().Add(0, 0, [double]$exportRange.Width, [double]$exportRange.Height)
    $chart = $chartObject.Chart
    $chart.ChartArea.Border.LineStyle = $xlNone
    $chart.Paste() | Out-Null
    $exported = $chart.Export($stagingOutputPath, "PNG", $false)
    if (-not (Test-Path -LiteralPath $stagingOutputPath -PathType Leaf)) {
        throw "Excel Chart.Export did not produce a PNG file (returned $exported)."
    }
    Move-Item -LiteralPath $stagingOutputPath -Destination $finalOutputPath -Force
    $stagingOutputPath = $null

    Write-Result $true $null @{
        output = $finalOutputPath
        sheet = $worksheet.Name
        last_row = $lastRow
        first_l_value_row = $firstDataRow
        hidden_rows = $hiddenRows
        visible_product_rows = $visibleProductRows
        export_range = "A1:L$lastRow"
    }
} catch {
    Write-Result $false $_.Exception.Message $null
    exit 1
} finally {
    if ($chartObject) {
        try { $chartObject.Delete() } catch {}
    }
    if ($renderWorkbook) {
        try { $renderWorkbook.Close($false) | Out-Null } catch {}
    }
    if ($sourceWorkbook) {
        try { $sourceWorkbook.Close($false) | Out-Null } catch {}
    }
    if ($excel) {
        try { $excel.Quit() | Out-Null } catch {}
        [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($excel)
    }
    if ($tempWorkbookPath -and (Test-Path -LiteralPath $tempWorkbookPath)) {
        Remove-Item -LiteralPath $tempWorkbookPath -Force -ErrorAction SilentlyContinue
    }
    if ($stagingOutputPath -and (Test-Path -LiteralPath $stagingOutputPath)) {
        Remove-Item -LiteralPath $stagingOutputPath -Force -ErrorAction SilentlyContinue
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}
