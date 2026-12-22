<#
.SYNOPSIS
Generalized read-only USB MTP photo/video exporter for Ricoh GR cameras (GR IV / GR III / GR IIIx).
Copies files from camera DCIM storage via Windows Shell.Application with strict byte-size verification.
Never deletes or modifies files on the camera.
#>
param(
    [string]$DestDir,
    [string]$Storage = "",
    [string]$Extensions = "",
    [switch]$SkipExisting,
    [switch]$PreserveSubfolders,
    [switch]$ListOnly
)

$ErrorActionPreference = 'Stop'

# Shell.Application CopyHere over WPD/MTP requires a Single-Threaded Apartment (STA).
# PowerShell 7 (pwsh) defaults to MTA; transparently relaunch in Windows PowerShell -STA if needed.
if ([System.Threading.Thread]::CurrentThread.GetApartmentState() -ne [System.Threading.ApartmentState]::STA) {
    $argList = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-STA', '-File', $PSCommandPath)
    if ($DestDir)            { $argList += @('-DestDir', $DestDir) }
    if ($Storage)            { $argList += @('-Storage', $Storage) }
    if ($Extensions)         { $argList += @('-Extensions', $Extensions) }
    if ($SkipExisting)       { $argList += '-SkipExisting' }
    if ($PreserveSubfolders) { $argList += '-PreserveSubfolders' }
    if ($ListOnly)           { $argList += '-ListOnly' }
    & powershell.exe @argList
    exit $LASTEXITCODE
}

if (-not $ListOnly -and -not $DestDir) {
    throw "Provide -DestDir <path> or pass -ListOnly."
}

$extFilter = @()
if ($Extensions) {
    $extFilter = $Extensions.Split(',') | ForEach-Object {
        $e = $_.Trim().ToUpper()
        if ($e -and -not $e.StartsWith('.')) { ".$e" } else { $e }
    } | Where-Object { $_ }
}

$shell = New-Object -ComObject Shell.Application
$gr = $shell.NameSpace(17).Items() | Where-Object {
    $_.Name -match 'RICOH|GR\b' -or $_.Path -match 'vid_25fb|vid_05ca|vid_0a17'
} | Select-Object -First 1

if (-not $gr) {
    throw "No Ricoh GR camera detected under This PC. Ensure camera is powered on (not charging-only) with a data USB cable."
}

Write-Output "Camera: $($gr.Name)"

$manifest = @()
$srcFolders = @()

foreach ($st in $gr.GetFolder.Items()) {
    if ($Storage -and ($st.Name -notmatch [regex]::Escape($Storage))) {
        continue
    }
    $dcim = $st.GetFolder.Items() | Where-Object { $_.Name -eq 'DCIM' } | Select-Object -First 1
    if (-not $dcim) { continue }
    foreach ($sub in $dcim.GetFolder.Items()) {
        $folderItems = @()
        foreach ($f in $sub.GetFolder.Items()) {
            $ext = [System.IO.Path]::GetExtension($f.Name).ToUpper()
            if ($extFilter.Count -gt 0 -and ($extFilter -notcontains $ext)) {
                continue
            }
            $szObj = $f.ExtendedProperty("System.Size")
            $sz = if ($null -ne $szObj) { [int64]$szObj } else { [int64]-1 }
            $entry = [PSCustomObject]@{
                Storage = $st.Name
                Folder  = $sub.Name
                Name    = $f.Name
                Ext     = $ext
                Size    = $sz
                Item    = $f
            }
            $manifest += $entry
            $folderItems += $entry
        }
        if ($folderItems.Count -gt 0) {
            $srcFolders += [PSCustomObject]@{
                Storage = $st.Name
                Folder  = $sub.Name
                ShellSub = $sub
                TotalInFolder = @($sub.GetFolder.Items()).Count
                Matched = $folderItems
            }
        }
    }
}

$totalCount = $manifest.Count
$knownSizeItems = $manifest | Where-Object { $_.Size -ge 0 }
$totalBytes = [int64](($knownSizeItems | Measure-Object -Property Size -Sum).Sum)

$extSummary = ($manifest | Group-Object Ext | Sort-Object Name | ForEach-Object { "$($_.Name)=$($_.Count)" }) -join ', '
Write-Output ("Matched: {0} files ({1:N2} MB) | Types: {2}" -f $totalCount, ($totalBytes / 1MB), $extSummary)
foreach ($sf in $srcFolders) {
    Write-Output ("  [{0}] DCIM\{1}: {2} matched (of {3} total)" -f $sf.Storage, $sf.Folder, $sf.Matched.Count, $sf.TotalInFolder)
}

if ($ListOnly -or $totalCount -eq 0) {
    exit 0
}

# Automatically preserve subfolders if duplicate filenames exist across DCIM folders
$dupNames = $manifest | Group-Object Name | Where-Object { $_.Count -gt 1 }
if ($dupNames.Count -gt 0 -and -not $PreserveSubfolders) {
    Write-Output "Detected duplicate filenames across DCIM folders; enabling -PreserveSubfolders to prevent overwrites."
    $PreserveSubfolders = $true
}

if (-not (Test-Path -LiteralPath $DestDir)) {
    New-Item -ItemType Directory -Path $DestDir -Force | Out-Null
}
$destFull = (Resolve-Path -LiteralPath $DestDir).Path

# Assign target directory and full target path per manifest entry
foreach ($m in $manifest) {
    $tDir = if ($PreserveSubfolders) { Join-Path $destFull $m.Folder } else { $destFull }
    if (-not (Test-Path -LiteralPath $tDir)) {
        New-Item -ItemType Directory -Path $tDir -Force | Out-Null
    }
    $m | Add-Member -NotePropertyName TargetDir  -NotePropertyValue $tDir
    $m | Add-Member -NotePropertyName TargetPath -NotePropertyValue (Join-Path $tDir $m.Name)
}

# Filter out already-verified files when -SkipExisting is enabled
$toCopy = @()
$skippedCount = 0
foreach ($m in $manifest) {
    if ($SkipExisting -and (Test-Path -LiteralPath $m.TargetPath)) {
        $existingLen = (Get-Item -LiteralPath $m.TargetPath).Length
        if ($m.Size -lt 0 -or $existingLen -eq $m.Size) {
            $skippedCount++
            continue
        }
    }
    $toCopy += $m
}

if ($skippedCount -gt 0) {
    Write-Output ("Skipping {0} already-verified existing files; {1} remaining to copy." -f $skippedCount, $toCopy.Count)
}

if ($toCopy.Count -eq 0) {
    Write-Output "ALL_FILES_VERIFIED=True"
    exit 0
}

# Copy options: 0x04 (FOF_SILENT) | 0x10 (FOF_NOCONFIRMATION) | 0x200 (FOF_NOCONFIRMMKDIR) | 0x400 (FOF_NOERRORUI)
$copyFlags = 0x04 -bor 0x10 -bor 0x200 -bor 0x400
$sw = [System.Diagnostics.Stopwatch]::StartNew()

# Bulk CopyHere is dramatically faster on WPD/MTP when copying an entire unfiltered folder
$canBulk = ($extFilter.Count -eq 0) -and ($skippedCount -eq 0)

if ($canBulk) {
    foreach ($sf in $srcFolders) {
        $targetDir = if ($PreserveSubfolders) { Join-Path $destFull $sf.Folder } else { $destFull }
        $destNs = $shell.NameSpace($targetDir)
        Write-Output ("Starting bulk CopyHere for DCIM\{0} ({1} items) -> {2}" -f $sf.Folder, $sf.TotalInFolder, $targetDir)
        $destNs.CopyHere($sf.ShellSub.GetFolder.Items(), $copyFlags)
    }

    $lastBytes = -1
    $stallSeconds = 0
    $maxStallSeconds = 25
    while ($true) {
        $okCount = 0
        $curBytes = [int64]0
        foreach ($m in $toCopy) {
            if (Test-Path -LiteralPath $m.TargetPath) {
                $len = (Get-Item -LiteralPath $m.TargetPath).Length
                $curBytes += $len
                if ($m.Size -lt 0 -or $len -eq $m.Size) {
                    $okCount++
                }
            }
        }
        if ($okCount -eq $toCopy.Count) {
            Write-Output ("Bulk copy complete: {0}/{1} verified ({2:N2} MB) in {3:N1}s" -f $okCount, $toCopy.Count, ($curBytes / 1MB), $sw.Elapsed.TotalSeconds)
            break
        }
        if ($curBytes -eq $lastBytes) {
            $stallSeconds += 2
        } else {
            $stallSeconds = 0
            $lastBytes = $curBytes
            Write-Output ("Progress: {0}/{1} verified, {2:N2}/{3:N2} MB ({4:N1}s)" -f $okCount, $toCopy.Count, ($curBytes / 1MB), ($totalBytes / 1MB), $sw.Elapsed.TotalSeconds)
        }
        if ($stallSeconds -ge $maxStallSeconds) {
            Write-Output ("Bulk copy stalled at {0}/{1}; falling back to per-file copy for remaining items..." -f $okCount, $toCopy.Count)
            break
        }
        Start-Sleep -Seconds 2
    }
}

# Copy any remaining / filtered / mismatched files individually
$remaining = @()
foreach ($m in $toCopy) {
    if (-not (Test-Path -LiteralPath $m.TargetPath)) {
        $remaining += $m
    } else {
        $len = (Get-Item -LiteralPath $m.TargetPath).Length
        if ($m.Size -ge 0 -and $len -ne $m.Size) {
            $remaining += $m
        }
    }
}

if ($remaining.Count -gt 0) {
    Write-Output ("Copying {0} file(s) individually..." -f $remaining.Count)
    $nsCache = @{}
    $idx = 0
    foreach ($m in $remaining) {
        $idx++
        if (-not $nsCache.ContainsKey($m.TargetDir)) {
            $nsCache[$m.TargetDir] = $shell.NameSpace($m.TargetDir)
        }
        if (Test-Path -LiteralPath $m.TargetPath) {
            Remove-Item -LiteralPath $m.TargetPath -Force
        }
        $nsCache[$m.TargetDir].CopyHere($m.Item, $copyFlags)
        $waited = 0.0
        while ($waited -lt 45.0) {
            if (Test-Path -LiteralPath $m.TargetPath) {
                $len = (Get-Item -LiteralPath $m.TargetPath).Length
                if ($m.Size -lt 0 -or $len -eq $m.Size) { break }
            }
            Start-Sleep -Milliseconds 400
            $waited += 0.4
        }
        if ($idx % 20 -eq 0 -or $idx -eq $remaining.Count) {
            Write-Output ("  Per-file progress: {0}/{1} ({2:N1}s)" -f $idx, $remaining.Count, $sw.Elapsed.TotalSeconds)
        }
    }
}

# Final strict verification across all matched manifest entries
$verified = 0
$failed = @()
$finalBytes = [int64]0
foreach ($m in $manifest) {
    if (Test-Path -LiteralPath $m.TargetPath) {
        $len = (Get-Item -LiteralPath $m.TargetPath).Length
        if ($m.Size -lt 0 -or $len -eq $m.Size) {
            $verified++
            $finalBytes += $len
        } else {
            $failed += "$($m.Folder)\$($m.Name) (expected $($m.Size), got $len)"
        }
    } else {
        $failed += "$($m.Folder)\$($m.Name) (missing)"
    }
}

$sw.Stop()
$speedMBs = if ($sw.Elapsed.TotalSeconds -gt 0) { ($finalBytes / 1MB) / $sw.Elapsed.TotalSeconds } else { 0 }
Write-Output "=== FINAL VERIFICATION ==="
Write-Output ("Verified : {0}/{1} (skipped {2})" -f $verified, $totalCount, $skippedCount)
Write-Output ("TotalSize: {0:N2} MB (Expected {1:N2} MB)" -f ($finalBytes / 1MB), ($totalBytes / 1MB))
Write-Output ("Elapsed  : {0:N1}s (~{1:N1} MB/s)" -f $sw.Elapsed.TotalSeconds, $speedMBs)

if ($failed.Count -gt 0) {
    Write-Output ("FAILED ({0}):" -f $failed.Count)
    $failed | Select-Object -First 20 | ForEach-Object { Write-Output "  - $_" }
    exit 2
}

Write-Output "ALL_FILES_VERIFIED=True"
