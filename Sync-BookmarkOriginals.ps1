# Scheduled entry point for "BookmarkLocal.ps1 sync". Starts in Windows PowerShell 5.1,
# finds PowerShell 7.5 or later, and records one status line. It never reads X.
# Keep this file ASCII: 5.1 reads it with the system code page.
param([Parameter(Mandatory=$true)][string]$Source)
$ErrorActionPreference='Stop'
$status=Join-Path $env:LOCALAPPDATA 'x-context\bookmark-sync-status.txt'
$result='FAILED unexpected error'
$code=1
try {
    # The Codex runtime moves to a new folder with each update, so look it up every time.
    $found=@(Join-Path $env:ProgramFiles 'PowerShell\7\pwsh.exe')
    $found+=@(Get-AppxPackage -Name 'OpenAI.CodexPrimaryRuntime*' | Sort-Object {[version]$_.Version} -Descending |
        ForEach-Object {Join-Path $_.InstallLocation 'dependencies\native\powershell\pwsh.exe'})
    $pwsh=$found | Where-Object {(Test-Path -LiteralPath $_) -and [version](Get-Item -LiteralPath $_).VersionInfo.FileVersion -ge [version]'7.5'} | Select-Object -First 1
    if(!$pwsh){$result='FAILED PowerShell 7.5 or later not found'}
    else {
        $ErrorActionPreference='Continue'
        $output=@(& $pwsh -NoLogo -NoProfile -NonInteractive -File (Join-Path $PSScriptRoot 'BookmarkLocal.ps1') sync -Source $Source 2>&1 | ForEach-Object {"$_"})
        $code=$LASTEXITCODE
        $ErrorActionPreference='Stop'
        # Only these two known shapes are recorded, so no post text can reach the file.
        $done=$output | Where-Object {$_ -cmatch '^files=[0-9]+ originals=[0-9]+ added=[0-9]+ changed=[0-9]+ removed=[0-9]+$'} | Select-Object -Last 1
        $why=[regex]::Match(($output -join "`n"),'Bookmark validation failed: [A-Za-z0-9 ._-]+').Value
        if($code -eq 0 -and $done){$result="OK $done"}
        else {
            if($code -eq 0){$code=1}
            $result=if($why){"FAILED $why"}else{"FAILED sync exit $code"}
        }
    }
} catch {$code=1}
[IO.File]::WriteAllText($status,"$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $result`r`n")
exit $code
