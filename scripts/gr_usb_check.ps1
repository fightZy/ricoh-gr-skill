<#
.SYNOPSIS
Read-only probe for connected Ricoh GR cameras over USB (WPD/MTP, Logical Disks, PnP).
Works for any Ricoh GR IV / GR III / GR IIIx device without hardcoded IDs.
#>
param(
    [switch]$IncludeHistory
)

Write-Output "=== This PC Portable / Camera Devices ==="
$shell = New-Object -ComObject Shell.Application
$foundGr = $false
foreach ($item in $shell.NameSpace(17).Items()) {
    if ($item.Name -match 'RICOH|GR\b' -or $item.Path -match 'vid_25fb|vid_05ca|vid_0a17' -or $item.Type -match '相机|Camera|便携|Portable') {
        Write-Output "$($item.Name) | $($item.Type) | $($item.Path)"
        if ($item.Name -match 'RICOH|GR\b' -or $item.Path -match 'vid_25fb|vid_05ca|vid_0a17') {
            $foundGr = $true
            foreach ($storage in $item.GetFolder.Items()) {
                Write-Output "  [Storage] $($storage.Name) ($($storage.Type))"
                foreach ($sub in $storage.GetFolder.Items()) {
                    Write-Output "    - $($sub.Name) ($($sub.Type))"
                }
            }
        }
    }
}
if (-not $foundGr) {
    Write-Output "(No Ricoh GR portable device detected in This PC)"
}

Write-Output "`n=== Present Ricoh / WPD / Image PnP Devices ==="
Get-PnpDevice -PresentOnly | Where-Object {
    $_.InstanceId -match 'VID_25FB|VID_05CA|VID_0A17' -or
    $_.FriendlyName -match 'RICOH|\bGR\s*(IV|III|4|3)'
} | Select-Object Status, Class, FriendlyName, InstanceId, Service | Format-Table -AutoSize

Write-Output "=== Removable / External Disks ==="
Get-CimInstance Win32_LogicalDisk | Where-Object { $_.DriveType -in @(2, 3) } |
    Select-Object DeviceID, VolumeName, DriveType,
        @{N='SizeGB';E={[math]::Round($_.Size / 1GB, 1)}},
        @{N='FreeGB';E={[math]::Round($_.FreeSpace / 1GB, 1)}} |
    Format-Table -AutoSize

if ($IncludeHistory) {
    Write-Output "=== Offline Ricoh PnP History ==="
    Get-PnpDevice | Where-Object {
        $_.InstanceId -match 'VID_25FB|VID_05CA|VID_0A17' -or
        $_.FriendlyName -match 'RICOH|\bGR\s*(IV|III|4|3)'
    } | Select-Object Status, Present, Class, FriendlyName, InstanceId | Format-Table -AutoSize
}
