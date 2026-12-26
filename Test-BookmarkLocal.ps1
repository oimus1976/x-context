# Synthetic local test. No user store and no network.
$ErrorActionPreference='Stop'
$root=Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid())
$previous=$env:LOCALAPPDATA
try {
    $env:LOCALAPPDATA=$root
    $dir=Join-Path $root 'x-context/data'
    New-Item -ItemType Directory $dir | Out-Null
    function Write-Fixture($name,$value){
        $bytes=[Text.Encoding]::UTF8.GetBytes(($value|ConvertTo-Json -Depth 6))
        [IO.File]::WriteAllBytes((Join-Path $dir $name),[Security.Cryptography.ProtectedData]::Protect($bytes,$null,'CurrentUser'))
    }
    $source=Get-Content (Join-Path $PSScriptRoot 'BookmarkLocal.ps1') -Raw
    $start=$source.IndexOf('function Read-Page(')
    $end=$source.IndexOf('$lock=')
    if($start -lt 0 -or $end -le $start){throw 'invalid fixture boundary'}
    $mock=@"
function Read-Page(`$cursor){
    Add-Content (Join-Path `$env:LOCALAPPDATA 'calls') 'one'
    @{operation='bookmarks';subject=@{id=`$fixtureOwner};items=@(@{id='1';text='existing'},@{id='999';text='新規テスト'});page=@{complete=`$true;next_token=`$null}}
}
"@
    $file=Join-Path $root 'fixture.ps1'
    ($source.Substring(0,$start)+$mock+[Environment]::NewLine+$source.Substring($end)) | Set-Content $file
    Write-Fixture 'bookmarks-full-index-v1.dpapi' @{schema=1;identity='42';items=@{'1'='existing'}}
    '{"subject":{"id":"42"},"items":[]}' | Set-Content (Join-Path $dir 'bookmarks-v1.json')
    $archive=@{}
    2..4 | ForEach-Object {$archive[[string]$_]='保存済み'}
    $state=@{owner='42';archive=$archive;items=@{}}
    Write-Fixture 'bookmark-delta-v1.dpapi' $state
    $fixtureOwner='43'
    $failed=$false
    try {& $file daily} catch {$failed=$_.Exception.Message -eq 'Bookmark validation failed'}
    if(!$failed -or (& $file get 999) -ne '[]'){throw 'owner mismatch'}
    if((& $file search '保存済み'|ConvertFrom-Json).Count -ne 3){throw 'archive lost'}
    Write-Fixture 'bookmark-delta-v1.dpapi' $state
    $fixtureOwner='42'
    & $file daily
    & $file daily
    if(@(Get-Content (Join-Path $root 'calls')).Count -ne 2){throw 'duplicate call'}
    if((& $file search '新規' | ConvertFrom-Json).source -ne 'https://x.com/i/web/status/999'){throw 'citation'}
    & $file verify
} finally {$env:LOCALAPPDATA=$previous}
