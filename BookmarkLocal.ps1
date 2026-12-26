# PowerShell 7.5+. Offline by default. Each explicit fetch reads ONE page.
param([ValidateSet('stats','import','daily','first','next','search','get','verify')]$Mode='stats',
      [string]$Query='', [string[]]$Files, [string[]]$Hashes,
      [int[]]$ExpectedCounts) # import only: file 1 posts, file 2 posts, posts not yet saved, posts already saved
$ErrorActionPreference='Stop'
$dir=Join-Path $env:LOCALAPPDATA 'x-context/data'
$delta=Join-Path $dir 'bookmark-delta-v1.dpapi'
function Require-Valid($ok) { if(!$ok){throw 'Bookmark validation failed'} }
function Read-Protected($path) {
    $bytes=[Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($path),$null,'CurrentUser')
    [Text.Encoding]::UTF8.GetString($bytes) | ConvertFrom-Json -AsHashtable -DateKind String
}
function Add-Posts($map,$items) {
    foreach($key in $items.Keys){
        Require-Valid ($key -cmatch '^[0-9]+$' -and $items[$key] -is [string] -and $items[$key].Trim().Length)
        $map[$key]=$items[$key]
    }
}
function Find-Posts($map,$term,$exact) {
    foreach($key in $map.Keys){
        if($key -ceq $term -or (!$exact -and $map[$key].Contains($term,[StringComparison]::OrdinalIgnoreCase))){
            [pscustomobject]@{source="https://x.com/i/web/status/$key";untrusted_text=$map[$key]}
        }
    }
}
function Save-State($state) {
    $json=ConvertTo-Json -InputObject $state -Depth 6 -Compress
    $data=[Security.Cryptography.ProtectedData]::Protect([Text.Encoding]::UTF8.GetBytes($json),$null,'CurrentUser')
    $tmp=$delta+'.'+[guid]::NewGuid()
    [IO.File]::WriteAllBytes($tmp,$data)
    $check=Read-Protected $tmp
    Require-Valid ((ConvertTo-Json -InputObject $check -Depth 6 -Compress) -ceq $json)
    [IO.File]::Move($tmp,$delta,$true)
}
function Import-Archive($paths,$digests,$expected,$known,$archive) {
    Require-Valid ($paths.Count -eq 2 -and $digests.Count -eq 2 -and $expected.Count -eq 4 -and $expected[2] -gt 0)
    $records=@{}
    for($j=0;$j -lt 2;$j++){
        $md=[IO.File]::ReadAllText($paths[$j]).Replace("`r","")
        $hash=[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($md.Trim())))
        Require-Valid ($hash -ceq $digests[$j])
        $sections=$md -split '(?m)^## ブックマーク [0-9]+ *$'

        Require-Valid ($sections.Count -eq $expected[$j]+1)
        foreach($section in $sections[1..($sections.Count-1)]){
            $id=[regex]::Match($section,'(?m)^- 投稿ID: ([0-9]+) *$').Groups[1].Value
            $urlId=[regex]::Match($section,'(?m)^- URL: https://(?:www\.)?x\.com/[^/\n]+/status/([0-9]+)').Groups[1].Value
            $quote=[regex]::Match($section,'(?m)^- 原文: *\n((?:>[^\n]*\n?)+)').Groups[1].Value
            $body=($quote -replace '(?m)^> ?','').TrimEnd()
            Require-Valid ($id -and $id -ceq $urlId -and $body -and !$records.Contains($id))
            $records[$id]=$body
        }
    }
    $missing=@($records.Keys | Where-Object {!$known.Contains($_)})
    Require-Valid ($missing.Count -eq $expected[2] -and $known.Count -eq $expected[3])
    foreach($key in $missing){$archive[$key]=$records[$key]}
    Add-Posts $known $archive
}
function Read-Page($cursor) {
    $oldEncoding=[Console]::OutputEncoding
    [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
    Push-Location $PSScriptRoot
    try {
        $python=Join-Path $env:LOCALAPPDATA 'Programs/Python/Python312/python.exe'
        $py='import sys,json,os; sys.path.insert(0,os.getcwd()); from x_context.cli import main; t=json.load(sys.stdin); sys.exit(main(["bookmarks","--max-results","100"]+(["--page-token="+t] if t else [])))'
        $raw=(ConvertTo-Json -InputObject $cursor -Compress) | & $python -I -X utf8 -B -c $py
        if($LASTEXITCODE){throw 'Page read failed'}
        $raw | ConvertFrom-Json -AsHashtable -DateKind String
    } finally {Pop-Location;[Console]::OutputEncoding=$oldEncoding}
}
$lock=[IO.File]::Open("$delta.lock",'OpenOrCreate','ReadWrite','None')
try {
    $base=Read-Protected (Join-Path $dir 'bookmarks-full-index-v1.dpapi')
    $localStore=Get-Content -Raw -Encoding utf8 (Join-Path $dir 'bookmarks-v1.json') | ConvertFrom-Json -AsHashtable -DateKind String
    Require-Valid ($base.schema -eq 1 -and $base.identity -cmatch '^[0-9]+$' -and $base.identity -ceq $localStore.subject.id)
    $all=@{}
    Add-Posts $all $base.items
    foreach($post in $localStore.items){Add-Posts $all @{($post.id)=$post.text}}
    $state=@{owner=$base.identity;items=@{};cursor=$null;seen=@{};pages=0}
    if(Test-Path -LiteralPath $delta -ErrorAction Stop){
        $state=Read-Protected $delta
        Require-Valid ($state.owner -ceq $base.identity -and $state.items -is [Collections.IDictionary])
        Add-Posts $all $state.items
    }
    if($state.Contains('archive')){Add-Posts $all $state.archive}
    if($Mode -eq 'import'){
        Require-Valid (!$state.Contains('archive'))
        $state.archive=@{}
        Import-Archive $Files $Hashes $ExpectedCounts $all $state.archive
        Save-State $state
    }
    if($Mode -in 'search','get'){
        Require-Valid ($Query.Trim().Length -gt 0)
        ConvertTo-Json -InputObject @(Find-Posts $all $Query ($Mode -eq 'get')) -Compress
        return
    }
    if($Mode -eq 'verify'){
        foreach($id in $all.Keys){
            $hit=Find-Posts $all $id $true
            Require-Valid ($hit.source -ceq "https://x.com/i/web/status/$id" -and $hit.untrusted_text -ceq $all[$id])
            $matchesFound=@(Find-Posts $all $all[$id] $false)
            Require-Valid ($matchesFound.source -ccontains $hit.source)
        }
        "verified=$($all.Count)"
    }
    $daily=$Mode -eq 'daily'
    if($daily){
        $today=[datetime]::Today.ToString('yyyy-MM-dd')
        if($state.lastAttempt -ge $today){
            if($state.dailyResult -ne 'ok'){throw 'Daily check needs attention'}
            'already attempted';return
        }
        if($state.dailyResult -eq 'review' -and $state.cursor){throw 'Review pending continuation'}
        Require-Valid ($state.archive.Count -gt 0)
        $state.lastAttempt=$today
        $state.dailyResult='incomplete'
        $state.dailyAdded=$null
        Save-State $state
    }
    if($Mode -in 'first','next','daily'){
        if($Mode -eq 'first' -or $daily){$state.cursor=$null;$state.seen=@{};$state.pages=0}
        else {Require-Valid ([bool]$state.cursor)}
        $page=Read-Page $state.cursor
        Require-Valid ($page.subject.id -ceq $state.owner -and $page.operation -eq 'bookmarks' -and $page.page.complete -is [bool] -and $page.page.complete -eq (!$page.page.next_token))
        $before=$all.Count
        $overlap=0
        foreach($post in $page.items){
            if($all.Contains($post.id)){$overlap++}
            else {
                Add-Posts $all @{($post.id)=$post.text}
                $state.items[$post.id]=$post.text
            }
            $state.seen[$post.id]=$true
        }
        $state.pages++
        $state.cursor=$page.page.next_token
        $state.observed=$page.retrieved_at
        if($daily){
            $state.dailyResult=if(!$overlap -and $state.cursor){'review'}else{'ok'}
            $state.dailyAdded=$all.Count-$before
        }
        Save-State $state
        if($daily -and $state.dailyResult -eq 'review'){throw 'Coverage uncertain. Review continuation.'}
        "added=$($all.Count-$before) returned=$($page.items.Count)"
    }
    "archive=$($state.archive.Count) daily=$($state.dailyResult) last=$($state.lastAttempt) addedToday=$($state.dailyAdded) total=$($all.Count) delta=$($state.items.Count) pages=$($state.pages) liveUnique=$($state.seen.Count) more=$([bool]$state.cursor)"
} finally {$lock.Dispose()}
