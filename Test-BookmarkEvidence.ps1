$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'BookmarkEvidence.ps1')
$rows=@(1..5 | ForEach-Object {
    [pscustomobject]@{source="https://x.com/i/web/status/$_";untrusted_text=('長'*420+'架空音声 Alpha デモ '+('続'*410))}
})
$rows+=[pscustomobject]@{source='https://invalid.example/status/6';untrusted_text='架空音声 Alpha デモ'}
$result=@(Select-BookmarkEvidence $rows @('架空音声','alpha'))
if($result.Count -ne 1 -or $result[0].source -ne 'https://x.com/i/web/status/5'){throw 'limit or source'}
if($result[0].untrusted_excerpt.Length -gt 220 -or !$result[0].partial -or !$result[0].untrusted_excerpt.Contains('架空音声')){throw 'excerpt'}
if(@(Select-BookmarkEvidence $rows @('架空音声','無関係')).Count){throw 'weak match'}
if(@(Select-BookmarkEvidence $rows @('野球')).Count){throw 'irrelevant'}
if((& (Join-Path $PSScriptRoot 'Find-BookmarkEvidence.ps1') -Terms 'おすすめ') -ne '[]'){throw 'generic'}
'PASS: limit, source, excerpt, weak, unrelated, generic'
