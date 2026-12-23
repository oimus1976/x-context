# Invoke in PowerShell 7.5+ with one specific name or 2-4 topical phrases.
param([Parameter(Mandatory)][string[]]$Terms)
$ErrorActionPreference='Stop'
try {
    $keys=@($Terms | ForEach-Object {$_.Trim().Normalize()} | Select-Object -Unique)
    if($keys.Count -lt 1 -or $keys.Count -gt 4){throw 'terms'}
    $unique=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach($term in $keys){
        if($term.Length -lt 2 -or $term.Length -gt 48 -or $term -match '[\p{Cc}\p{Cf}]|https?://|@' -or !$unique.Add($term)){throw 'term'}
    }
    if($keys.Count -eq 1 -and ($keys[0].Length -lt 4 -or $keys[0] -in 'おすすめ','まとめて','教えてください','について','最新情報','まとめ','質問','お願い','情報収集')){
        '[]';return
    }
    . (Join-Path $PSScriptRoot 'BookmarkEvidence.ps1')
    $lookup=Join-Path $PSScriptRoot 'BookmarkLocal.ps1'
    $found=@{}
    foreach($term in $keys){
        $rows=(& $lookup -Mode search -Query $term) | ConvertFrom-Json -DateKind String
        foreach($row in $rows){$found[$row.source]=$row}
    }
    $evidence=@(Select-BookmarkEvidence -Rows @($found.Values) -Terms $keys)
    ConvertTo-Json -InputObject $evidence -Compress
} catch {throw 'Local bookmark evidence unavailable. Do not infer a match.'}
