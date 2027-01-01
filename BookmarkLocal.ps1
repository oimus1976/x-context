#requires -Version 7.5
# Offline lookup of the owner's saved bookmarks. No mode reads X.
# sync reads the Markdown originals that another agent writes to a Drive folder.
param([ValidateSet('stats','sync','search','get','verify')]$Mode='stats',
      [string]$Query='', [string]$Source='', [switch]$AllowRemoval)
$ErrorActionPreference='Stop'
$dir=Join-Path $env:LOCALAPPDATA 'x-context/data'
$delta=Join-Path $dir 'bookmark-delta-v1.dpapi'
$originals=Join-Path $dir 'bookmark-originals-v1.dpapi'
function Require-Valid($ok,$reason='store') { if(!$ok){throw "Bookmark validation failed: $reason"} }
function Read-Protected($path) {
    $bytes=[Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($path),$null,'CurrentUser')
    [Text.Encoding]::UTF8.GetString($bytes) | ConvertFrom-Json -AsHashtable -DateKind String
}
function Add-Posts($map,$items) {
    Require-Valid ($items -is [Collections.IDictionary])
    foreach($key in $items.Keys){
        Require-Valid ($key -cmatch '\A[0-9]+\z' -and $items[$key] -is [string])
        # A post without text cannot be searched. It must not block the others.
        if($items[$key].Trim().Length){$map[$key]=$items[$key]}
    }
}
function Format-Hit($map,$key) {
    [pscustomobject]@{source="https://x.com/i/web/status/$key";untrusted_text=$map[$key]}
}
function Find-Posts($map,$term) {
    $needle=$term.Normalize()
    foreach($key in $map.Keys){
        if($key -ceq $term -or $map[$key].Normalize().Contains($needle,[StringComparison]::OrdinalIgnoreCase)){Format-Hit $map $key}
    }
}
# The one way to tell that a line is there: ignore spaces, invisible characters and quote marks.
# Each such line must then have its exact form, so an unreadable one is never taken as absent.
# A quoted line still starts with '>', so post text never matches.
function Find-Line($lines,$pattern) {
    for($i=0;$i -lt $lines.Count;$i++){if(($lines[$i] -replace '[\s\p{Cf}"'']','') -match "\A$pattern"){$i}}
}
function Find-Item($lines,$label) {
    # A longer name or a note in brackets is another item.
    Find-Line $lines "[-*+]*$label(?![\p{L}_(（])"
}
function Read-Item($lines,$label,$form,$reason) {
    $at=@(Find-Item $lines $label)
    Require-Valid ($at.Count -eq 1) $reason
    $read=[regex]::Match($lines[$at[0]],$form)
    Require-Valid $read.Success $reason
    @{line=$at[0];value=$read.Groups[1].Value}
}
# Errors name the file and the broken rule, never the post.
function Read-Original($path) {
    $name=[IO.Path]::GetFileName($path)
    $lines=[IO.File]::ReadAllText($path,[Text.UTF8Encoding]::new($false,$true)).Replace("`r`n","`n").Split("`n")
    $close=[Array]::IndexOf($lines,'---',1)
    Require-Valid ($lines[0] -ceq '---' -and $close -gt 1) "$name front matter"
    $meta=@($lines[1..($close-1)])
    $null=Read-Item $meta 'source_type' '\Asource_type: "external"\z' "$name source type"
    $null=Read-Item $meta 'ai_generated' '\Aai_generated: false\z' "$name source type"
    $account=(Read-Item $meta 'account' '\Aaccount: "(@[A-Za-z0-9_]{1,15})"\z' "$name account").value
    $part=[regex]::Match($name,'-part([0-9]+)\.md\z')
    Require-Valid ($part.Groups[1].Length -le 4) "$name part"
    $number=1
    $total=1
    $split=@(Find-Item $meta 'part').Count -gt 0
    if($split){
        $declared=(Read-Item $meta 'part' '\Apart: ([0-9]{1,4}/[0-9]{1,4})\s*\z' "$name part").value.Split('/')
        $number=[int]$declared[0]
        $total=[int]$declared[1]
    }
    # A name without a part number is a whole set.
    $named=if($part.Success){[int]$part.Groups[1].Value}else{1}
    Require-Valid ($split -eq $part.Success -or (!$part.Success -and $total -eq 1)) "$name part"
    Require-Valid ($number -eq $named -and $number -ge 1 -and $number -le $total) "$name part"
    # Post text is always quoted with '>', so it cannot start one of these headings.
    $heads=@(for($i=$close+1;$i -lt $lines.Count;$i++){if($lines[$i].StartsWith('## ')){$i}})
    $read=@($heads | Where-Object {$lines[$_] -cmatch '\A## (ブックマーク [0-9]+|原本取込ID（[0-9]+件）)\s*\z'})
    Require-Valid (@(Find-Line $lines '##(ブックマーク[0-9]|原本取込ID[（(])').Count -eq $read.Count) "$name heading"
    $posts=[ordered]@{}
    $listed=$null
    for($h=0;$h -lt $heads.Count;$h++){
        $end=if($h+1 -lt $heads.Count){$heads[$h+1]}else{$lines.Count}
        $title=$lines[$heads[$h]]
        $body=@(for($i=$heads[$h]+1;$i -lt $end;$i++){$lines[$i]})
        if($title -cmatch '\A## 原本取込ID（([0-9]+)件）\s*\z'){
            Require-Valid ($null -eq $listed) "$name ID list"
            $count=[int]$Matches[1]
            # Every line in the code block is an ID. Outside it, a line that starts with a number is one too.
            $inside=$false
            $listed=@(foreach($line in $body){
                if($line.StartsWith('```')){$inside=!$inside;continue}
                if(($inside -and $line.Trim()) -or @(Find-Line @($line) '[-*+]*[0-9]').Count){
                    Require-Valid ($line -cmatch '\A[0-9]+\s*\z') "$name ID list entry"
                    $line.Trim()
                }
            })
            Require-Valid (!$inside -and $listed.Count -eq $count) "$name ID list count"
        }
        if($title -cnotmatch '\A## ブックマーク [0-9]+\s*\z'){
            # Only records quote text. A quoted line here was cut off from its record.
            Require-Valid (!($body -cmatch '\A\s*>').Count) "$name quoted text outside a record"
            continue
        }
        # Threads and quoted posts start at '####'. Only the bookmarked post is kept.
        $own=@(foreach($line in $body){if($line.StartsWith('####')){break};$line})
        $id=(Read-Item $own '投稿ID' '\A- 投稿ID: ([0-9]+)\s*\z' "$name record fields").value
        $url=(Read-Item $own 'URL' '\A- URL: (.*)\z' "$name record fields").value.Trim()
        $mark=(Read-Item $own '原文' '\A- 原文:\s*\z' "$name record fields").line
        Require-Valid ($url -cmatch "\Ahttps://x\.com/[A-Za-z0-9_]+/status/$id\z") "$name record URL"
        $text=[Collections.Generic.List[string]]::new()
        for($i=$mark+1;$i -lt $own.Count -and $own[$i].StartsWith('>');$i++){$text.Add(($own[$i] -replace '\A> ?',''))}
        # A line that lost its '>' must not shorten the text. The quote ends at an empty line,
        # the next field, or the separator, never at a heading, and no quoted line follows it.
        # The link list is a field with a note in its name and no value. A quoted post may
        # follow at once, but only with its author line, so a heading in the text still stops.
        $nested=$i -eq $own.Count -and $i+1 -lt $body.Count -and $body[$i+1] -cmatch '\A- 投稿者: @'
        Require-Valid ($nested -or ($i -lt $own.Count -and $own[$i] -cmatch '\A(\s*|- [^\s:]+:.*|- [^\s:（）]+（[^:（）]+）:\s*|---\s*)\z')) "$name record text"
        for(;$i -lt $own.Count;$i++){Require-Valid ($own[$i] -cnotmatch '\A\s*>') "$name record text"}
        $text=($text -join "`n").TrimEnd()
        Require-Valid ($text.Trim().Length -and !$posts.Contains($id)) "$name record text"
        $posts[$id]=$text
    }
    Require-Valid ($posts.Count -and $null -ne $listed -and ($listed -join ',') -ceq (@($posts.Keys) -join ',')) "$name ID list match"
    @{account=$account;set=($name -replace '(-part[0-9]+)?\.md\z','');number=$number;total=$total;posts=$posts}
}
function Read-Originals($folder) {
    Require-Valid ($folder -and (Test-Path -LiteralPath $folder -PathType Container)) 'source folder'
    $found=@(Get-ChildItem -LiteralPath $folder -File -Filter 'x-bookmarks-raw-*.md' | Sort-Object Name)
    Require-Valid $found.Count 'no originals'
    $files=@(foreach($file in $found){
        Require-Valid ($file.Name -cmatch '\Ax-bookmarks-raw-[0-9]{8}(-part[0-9]+)?\.md\z') "$($file.Name) name"
        Read-Original $file.FullName
    })
    Require-Valid (@($files.account | Select-Object -Unique -CaseInsensitive).Count -eq 1) 'more than one account'
    # A part that Drive has not delivered yet must stop the sync.
    foreach($group in ($files | Group-Object {$_.set})){
        # Each number is between 1 and the total, so distinct numbers make the set complete.
        $totals=@($group.Group.total | Select-Object -Unique)
        $numbers=@($group.Group.number | Select-Object -Unique)
        Require-Valid ($totals.Count -eq 1 -and $group.Count -eq $totals[0] -and $numbers.Count -eq $totals[0]) "$($group.Name) parts"
    }
    $posts=@{}
    foreach($file in $files){foreach($id in $file.posts.Keys){$posts[$id]=$file.posts[$id]}}
    @{schema=1;account=$files[0].account;files=$files.Count;items=$posts}
}
function Save-Originals($state) {
    $json=ConvertTo-Json -InputObject $state -Depth 4 -Compress
    $data=[Security.Cryptography.ProtectedData]::Protect([Text.Encoding]::UTF8.GetBytes($json),$null,'CurrentUser')
    $tmp=$originals+'.'+[guid]::NewGuid()
    try {
        $stream=[IO.FileStream]::new($tmp,'CreateNew','Write','None')
        try {$stream.Write($data,0,$data.Length);$stream.Flush($true)} finally {$stream.Dispose()}
        $check=Read-Protected $tmp
        Require-Valid ($check.items.Count -eq $state.items.Count) 'read back'
        foreach($id in $state.items.Keys){Require-Valid ($check.items[$id] -ceq $state.items[$id]) 'read back'}
        [IO.File]::Move($tmp,$originals,$true)
    } finally {if([IO.File]::Exists($tmp)){[IO.File]::Delete($tmp)}}
}
function Read-SavedOriginals {
    if(!(Test-Path -LiteralPath $originals -ErrorAction Stop)){return $null}
    $saved=Read-Protected $originals
    Require-Valid ($saved.schema -eq 1 -and $saved.account -is [string] -and $saved.items -is [Collections.IDictionary] -and $saved.items.Count)
    $saved
}
function Read-LocalStore {
    Get-Content -Raw -Encoding utf8 (Join-Path $dir 'bookmarks-v1.json') | ConvertFrom-Json -AsHashtable -DateKind String
}
# The originals name the account, the local store has its name and ID. X names ignore case.
# A local store without a name cannot be matched, so it stops too.
function Require-SameAccount($state,$store) {
    $name=$store.subject.username
    Require-Valid ($name -is [string] -and $name -and $state.account -ieq "@$name") 'account differs from the local store'
}
if($Mode -eq 'sync'){
    $lock=[IO.File]::Open("$originals.lock",'OpenOrCreate','ReadWrite','None')
    try {
        $state=Read-Originals $Source
        Require-SameAccount $state (Read-LocalStore)
        $saved=Read-SavedOriginals
        $before=if($saved){$saved.items}else{@{}}
        Require-Valid (!$saved -or $saved.account -ieq $state.account) 'account changed'
        $removed=@($before.Keys | Where-Object {!$state.items.Contains($_)}).Count
        Require-Valid ($AllowRemoval -or !$removed) "$removed saved posts are missing from the originals"
        $added=@($state.items.Keys | Where-Object {!$before.Contains($_)}).Count
        $changed=@($state.items.Keys | Where-Object {$before.Contains($_) -and $before[$_] -cne $state.items[$_]}).Count
        Save-Originals $state
        "files=$($state.files) originals=$($state.items.Count) added=$added changed=$changed removed=$removed"
    } finally {$lock.Dispose()}
    return
}
$base=Read-Protected (Join-Path $dir 'bookmarks-full-index-v1.dpapi')
$localStore=Read-LocalStore
Require-Valid ($base.schema -eq 1 -and $base.identity -cmatch '\A[0-9]+\z' -and $base.identity -ceq $localStore.subject.id)
$all=@{}
Add-Posts $all $base.items
foreach($post in $localStore.items){Add-Posts $all @{($post.id)=$post.text}}
if(Test-Path -LiteralPath $delta -ErrorAction Stop){
    $state=Read-Protected $delta
    Require-Valid ($state.owner -ceq $base.identity)
    Add-Posts $all $state.items
    if($state.Contains('archive')){Add-Posts $all $state.archive}
}
$local=$all.Count
# Last, so the full text in the originals replaces a shortened saved copy.
$saved=Read-SavedOriginals
if($saved){
    Require-SameAccount $saved $localStore
    Add-Posts $all $saved.items
}
switch($Mode){
    'search' {
        Require-Valid ($Query.Trim().Length -gt 0) 'query'
        ConvertTo-Json -InputObject @(Find-Posts $all $Query) -Compress
    }
    'get' {
        Require-Valid ($Query -cmatch '\A[0-9]+\z') 'query'
        ConvertTo-Json -InputObject @(if($all.Contains($Query)){Format-Hit $all $Query}) -Compress
    }
    'verify' {
        # Every original must be served unchanged under its own post URL.
        Require-Valid $saved 'no saved originals'
        foreach($id in $saved.items.Keys){
            $hit=Format-Hit $all $id
            Require-Valid ($hit.source -cmatch "/status/$id\z" -and $hit.untrusted_text -ceq $saved.items[$id])
        }
        "verified=$($saved.items.Count)"
    }
    'stats' {"total=$($all.Count) local=$local originals=$(if($saved){$saved.items.Count}else{0}) originalsOnly=$($all.Count-$local)"}
}
