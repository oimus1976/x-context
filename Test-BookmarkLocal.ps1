#requires -Version 7.5
# Synthetic local test. No user store, no Drive folder and no network.
$ErrorActionPreference='Stop'
$script=Join-Path $PSScriptRoot 'BookmarkLocal.ps1'
$root=Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid())
$previous=$env:LOCALAPPDATA
function Assert($ok,$name){if(!$ok){throw "FAILED: $name"};"ok $name"}
function Assert-Stops($name,$reason,[scriptblock]$run){
    $message=''
    $before=if(Test-Path $saved){(Get-FileHash $saved).Hash}
    try {& $run | Out-Null} catch {$message=$_.Exception.Message}
    $after=if(Test-Path $saved){(Get-FileHash $saved).Hash}
    Assert ($message.Contains($reason)) "$name stops"
    Assert ($before -ceq $after -and !(Get-ChildItem $dir -Filter 'bookmark-originals-v1.dpapi.*-*')) "$name keeps the saved file"
    Assert (!$message.Contains('秘密の本文')) "$name hides the text"
}
function New-Record($n,$id,$text,$extra=''){
    $quoted=($text.Split("`n") | ForEach-Object {if($_){"> $_"}else{'>'}}) -join "`n"
    "## ブックマーク $n`n`n### @user_$n（表示 $n）`n`n- 投稿ID: $id`n- 投稿日時: 2026-01-01 00:00:00`n- URL: https://x.com/user_$n/status/$id`n- 原文:`n$quoted`n$extra`n---`n`n"
}
$fence='```'
function New-Original($records,$ids,$part='',$account='@owner'){
    $partLine=if($part){"part: $part`n"}
    "---`nsource_type: `"external`"`nai_generated: false`nfetched_at: `"2026-01-01`"`naccount: `"$account`"`n$partLine---`n`n# 原本`n`n"+($records -join '')+"## 原本取込ID（$(@($ids).Count)件）`n`n$fence`n$($ids -join "`n")`n$fence`n`n## 連投ID`n`n$fence`n101: 901`n$fence`n"
}
try {
    $env:LOCALAPPDATA=$root
    $dir=Join-Path $root 'x-context/data'
    $drive=Join-Path $root 'drive'
    $saved=Join-Path $dir 'bookmark-originals-v1.dpapi'
    New-Item -ItemType Directory $dir,$drive | Out-Null
    function Write-Fixture($name,$value){
        $bytes=[Text.Encoding]::UTF8.GetBytes(($value|ConvertTo-Json -Depth 6))
        [IO.File]::WriteAllBytes((Join-Path $dir $name),[Security.Cryptography.ProtectedData]::Protect($bytes,$null,'CurrentUser'))
    }
    function Write-Original($name,$text){[IO.File]::WriteAllText((Join-Path $drive $name),$text)}
    Write-Fixture 'bookmarks-full-index-v1.dpapi' @{schema=1;identity='42';items=@{'1'='索引の投稿';'101'='短い版'}}
    function Write-LocalStore($subject){
        "{`"subject`":$subject,`"items`":[{`"id`":`"2`",`"text`":`"手元の投稿`"},{`"id`":`"3`",`"text`":`"`"}]}" | Set-Content (Join-Path $dir 'bookmarks-v1.json')
    }
    Write-LocalStore '{"id":"42","username":"Owner"}'
    Write-Fixture 'bookmark-delta-v1.dpapi' @{owner='42';items=@{'4'='差分の投稿'};archive=@{'5'='以前の原本'}}

    Assert ((& $script stats) -ceq 'total=5 local=5 originals=0 originalsOnly=0') 'works before the first sync, skips a post without text'

    # The account must match the local store even when there is no earlier sync.
    Write-Original 'x-bookmarks-raw-20260101.md' (New-Original @(New-Record 1 101 '秘密の本文') @(101) '' '@other')
    Assert-Stops 'first sync of another account' 'account differs from the local store' {& $script sync -Source $drive}
    Write-Original 'x-bookmarks-raw-20260101.md' (New-Original @(New-Record 1 101 '秘密の本文') @(101))
    Write-LocalStore '{"id":"42"}'
    Assert-Stops 'local store without an account name' 'account differs from the local store' {& $script sync -Source $drive}
    Write-LocalStore '{"id":"42","username":"Owner"}'

    $thread="`n#### 連投（投稿者本人の自己返信、時系列、1件）`n`n##### 連投 1`n- 投稿ID: 901`n- 投稿日時: 2026-01-01 00:01:00`n- URL: https://x.com/user_1/status/901`n- 原文:`n> 連投だけの語`n"
    $a=New-Record 1 101 "長い版の全文`n`n## ブックマーク 9`n- 投稿ID: 999`n終わり" $thread
    $b=New-Record 2 102 'ガイド資料の投稿'
    Write-Original 'x-bookmarks-raw-20260101.md' (New-Original @($a,$b) @(101,102))
    Assert ((& $script sync -Source $drive) -ceq 'files=1 originals=2 added=2 changed=0 removed=0') 'first sync'
    Assert ((& $script stats) -ceq 'total=6 local=5 originals=2 originalsOnly=1') 'stats'
    $hit=& $script get 101 | ConvertFrom-Json
    Assert ($hit.untrusted_text -ceq "長い版の全文`n`n## ブックマーク 9`n- 投稿ID: 999`n終わり") 'full text replaces the short copy, quoted headings stay text'
    Assert ((& $script search 'ガイド資料'.Normalize('FormD') | ConvertFrom-Json).source -ceq 'https://x.com/i/web/status/102') 'search and citation'
    Assert ((& $script search '連投だけの語') -ceq '[]' -and (& $script get 999) -ceq '[]') 'thread and quoted text make no record'
    foreach($id in 1,2,4,5){Assert ((& $script get $id | ConvertFrom-Json).source.EndsWith("/$id")) "earlier post $id stays"}
    Assert ((& $script verify) -ceq 'verified=2') 'verify'

    $a2=New-Record 1 101 '訂正後の全文'
    Write-Original 'x-bookmarks-raw-20260101.md' (New-Original @($a2,$b) @(101,102))
    $p1=New-Original @(New-Record 1 103 '分割の一つ目') @(103) '1/2'
    $p2=New-Original @(New-Record 2 104 '分割の二つ目') @(104) '2/2'
    Write-Original 'x-bookmarks-raw-20260108-part1.md' $p1
    Assert-Stops 'missing part' 'parts' {& $script sync -Source $drive}
    Write-Original 'x-bookmarks-raw-20260108-part2.md' $p2
    Assert ((& $script sync -Source $drive) -ceq 'files=3 originals=4 added=2 changed=1 removed=0') 'parts and a correction'
    Assert ((& $script get 101 | ConvertFrom-Json).untrusted_text -ceq '訂正後の全文') 'correction is served'

    Write-Original 'x-bookmarks-raw-20260108-part1.md' ($p1.Replace('part: 1/2',"part: 1/2 `t"))
    Assert ((& $script sync -Source $drive) -ceq 'files=3 originals=4 added=0 changed=0 removed=0') 'spaces after a part are accepted'

    # The right number of files is not enough: the numbers must be 1 to the total.
    $x=New-Record 1 107 '秘密の本文'
    $y=New-Record 2 108 '秘密の本文'
    $sets=[ordered]@{
        'number above the total'=@{'part2'=@($x,107,'2/2');'part3'=@($y,108,'3/2')}
        'number zero'=@{'part0'=@($x,107,'0/2');'part1'=@($y,108,'1/2')}
        'same number twice'=@{'part1'=@($x,107,'1/2');'part01'=@($y,108,'01/2')}
        'number too long to read'=@{'part12345'=@($x,107,'')}
        'different totals'=@{'part1'=@($x,107,'1/2');'part2'=@($y,108,'2/3')}
    }
    foreach($name in $sets.Keys){
        foreach($part in $sets[$name].Keys){$v=$sets[$name][$part];Write-Original "x-bookmarks-raw-20260122-$part.md" (New-Original @($v[0]) @($v[1]) $v[2])}
        Assert-Stops $name 'part' {& $script sync -Source $drive}
        Remove-Item (Join-Path $drive 'x-bookmarks-raw-20260122-part*.md')
    }

    $bad='x-bookmarks-raw-20260115.md'
    # Real originals put the link list or a quoted post right after the quote, without an empty line.
    $links="- リンク（t.co → 展開先）:`n  - https://t.co/a1 → https://example.com/a`n  - カード: 「題名」（説明）"
    $nested="#### 引用ポスト`n- 投稿者: @user_9（表示 9）`n- 投稿ID: 909`n- 原文:`n> 引用だけの語"
    foreach($after in $links,"$links`n$nested",$nested){
        Write-Original $bad (New-Original @(New-Record 1 109 "本文`n`n終わり" $after) @(109))
        & $script sync -Source $drive -AllowRemoval | Out-Null
        Assert ((& $script get 109 | ConvertFrom-Json).untrusted_text -ceq "本文`n`n終わり") 'a link list or a quoted post ends the text and stays out of it'
    }
    Remove-Item (Join-Path $drive $bad)
    & $script sync -Source $drive -AllowRemoval | Out-Null
    $secret=New-Record 1 105 '秘密の本文'
    $broken=New-Record 1 105 "秘密の本文`n途中`n後半"
    $cases=[ordered]@{
        'quote broken by an empty line'=@('record text',(New-Original @($broken.Replace('> 途中','')) @(105)))
        'quote mark lost in the middle'=@('record text',(New-Original @($broken.Replace('> 途中','途中')) @(105)))
        'quote mark lost on the last line'=@('record text',(New-Original @($broken.Replace('> 後半','後半')) @(105)))
        'lost quote mark on a line that only looks like a link list'=@('record text',(New-Original @($broken.Replace('> 後半','- 参考（a → b）: 後半')) @(105)))
        'lost quote mark on a line that looks like a heading'=@('record text',(New-Original @($broken.Replace('> 後半','#### 後半')) @(105)))
        'quoted text after a link list'=@('record text',(New-Original @($broken.Replace('> 途中','- リンク（a → b）:')) @(105)))
        'part of a set named as a whole'=@('part',(New-Original @($secret) @(105) '1/2'))
        'part with a space at the end'=@('part',(New-Original @($secret) @(105) '1/2 '))
        'part with an unreadable value'=@('part',(New-Original @($secret) @(105) '1 of 2'))
        'part with a long number'=@('part',(New-Original @($secret) @(105) '00001/00002'))
        'part without a value'=@('part',(New-Original @($secret) @(105) 'x').Replace('part: x','part:'))
        'part with another key style'=@('part',(New-Original @($secret) @(105) 'x').Replace('part: x',' "Part" : 1/2'))
        'two parts'=@('part',(New-Original @($secret) @(105) "1/1`npart: 1/1"))
        'two accounts in one file'=@('account',(New-Original @($secret) @(105)).Replace('account: "@owner"',"account: `"@owner`"`naccount: `"@other`""))
        'two origins in one file'=@('source type',(New-Original @($secret) @(105)).Replace('ai_generated: false',"ai_generated: false`nai_generated: true"))
        'second source type'=@('source type',(New-Original @($secret) @(105)).Replace('ai_generated: false',"ai_generated: false`nsource_type: `"ai`""))
        'second unreadable ID'=@('record fields',(New-Original @($secret.Replace('- 投稿ID: 105',"- 投稿ID: 105`n- 投稿ID: 10x")) @(105)))
        'second unreadable URL'=@('record fields',(New-Original @($secret.Replace('- 原文:',"- URL:https://x.com/a/status/106`n- 原文:")) @(105)))
        'second unreadable text field'=@('record fields',(New-Original @($secret.Replace('- 原文:',"- 原文: 途中`n- 原文:")) @(105)))
        'part with other spaces'=@('part',(New-Original @($secret) @(105) 'x').Replace('part: x',"$([char]0x3000)part$([char]0xA0): 1/2"))
        'second account with a space first'=@('account',(New-Original @($secret) @(105)).Replace('account: "@owner"',"account: `"@owner`"`n account : `"@other`""))
        'ID list entry with a space first'=@('ID list',(New-Original @($secret) @(105)).Replace("`n105`n","`n105`n 106`n"))
        'unreadable ID list entry'=@('ID list',(New-Original @($secret) @(105)).Replace("`n105`n","`n105`n10x`n"))
        'second ID list with other spaces'=@('heading',((New-Original @($secret) @(105))+"`n ##  原本取込ID（1件）`n`n106`n"))
        'record heading with other spaces'=@('heading',(New-Original @($secret,(New-Record 2 106 '秘密の本文').Replace('## ブックマーク 2','##  ブックマーク 2')) @(105)))
        'part without a colon'=@('part',(New-Original @($secret) @(105) 'x').Replace('part: x','part 1/2'))
        'ID list mismatch'=@('ID list match',(New-Original @($secret) @(106)))
        'cut file'=@('ID list match',(New-Original @($secret) @(105)).Split('## 原本取込ID')[0])
        'URL of another post'=@('record URL',(New-Original @($secret.Replace('status/105','status/106')) @(105)))
        'record without text'=@('record text',(New-Original @($secret.Replace('> 秘密の本文','')) @(105)))
        'AI-written file'=@('source type',(New-Original @($secret) @(105)).Replace('ai_generated: false','ai_generated: true'))
        'another account'=@('more than one account',(New-Original @($secret) @(105) '' '@other'))
    }
    # Each record field, repeated with different spaces.
    foreach($field in '投稿ID: 106','URL: https://x.com/a/status/106','原文:'){
        foreach($lead in ' - ','-  ',"`t-`t",'-',"$([char]0x3000)- "){
            $cases["second '$lead$field'"]=@('record fields',(New-Original @($secret.Replace('- 原文:',"$lead$field`n- 原文:")) @(105)))
        }
        $cases["second '$field' with a space before the colon"]=@('record fields',(New-Original @($secret.Replace('- 原文:',"- $($field -replace ':(?!//)',' :')`n- 原文:")) @(105)))
    }
    $cases['second ID without a colon']=@('record fields',(New-Original @($secret.Replace('- 原文:',"- 投稿ID 106`n- 原文:")) @(105)))
    # Anything in the ID list block that is not an ID.
    foreach($entry in '106,','x106','#106','１０６','- 106','106 107','ID: 106','?'){
        $cases["ID list entry '$entry'"]=@('ID list',(New-Original @($secret) @(105)).Replace("`n105`n","`n105`n$entry`n"))
    }
    # A line of the text that lost its '>' and now looks like structure, in the middle and at the end.
    foreach($lost in '## ブックマーク 2x','## ブックマーク','## 見出し','## 連投ID','#### 見出し','#### 連投（1件）','### 見出し','- 箇条書き'){
        $cases["lost quote mark before '$lost'"]=@('validation failed',(New-Original @($broken.Replace('> 途中',$lost)) @(105)))
        $cases["lost quote mark before a last '$lost'"]=@('validation failed',(New-Original @($broken.Replace('> 後半',$lost)) @(105)))
        # After an empty line '####' is how a thread starts.
        if(!$lost.StartsWith('####')){$cases["lost quote mark after an empty line before '$lost'"]=@('validation failed',(New-Original @($broken.Replace('> 途中',"`n$lost")) @(105)))}
    }
    foreach($name in $cases.Keys){
        Write-Original $bad $cases[$name][1]
        Assert-Stops $name $cases[$name][0] {& $script sync -Source $drive}
    }
    Remove-Item (Join-Path $drive $bad)
    Write-Original 'x-bookmarks-raw-20260108-copy.md' $p1
    Assert-Stops 'unexpected name' 'name' {& $script sync -Source $drive}
    Remove-Item (Join-Path $drive 'x-bookmarks-raw-20260108-copy.md')
    Assert-Stops 'missing folder' 'source folder' {& $script sync -Source (Join-Path $root 'none')}
    Remove-Item (Join-Path $drive 'x-bookmarks-raw-20260108-part*.md')
    Assert-Stops 'vanished originals' '2 saved posts are missing' {& $script sync -Source $drive}
    $held=[IO.File]::Open("$saved.lock",'OpenOrCreate','ReadWrite','None')
    try {Assert-Stops 'second sync at the same time' 'being used' {& $script sync -Source $drive -AllowRemoval}} finally {$held.Dispose()}
    Assert ((& $script sync -Source $drive -AllowRemoval) -ceq 'files=1 originals=2 added=0 changed=0 removed=2') 'removal needs the switch'
    Assert ((& $script get 103) -ceq '[]') 'removed post is gone'

    # X names ignore case, between files and against the saved copy.
    Write-Original 'x-bookmarks-raw-20260129.md' (New-Original @(New-Record 1 109 '表記の違う原本') @(109) '' '@OWNER')
    Assert ((& $script sync -Source $drive) -ceq 'files=2 originals=3 added=1 changed=0 removed=0') 'account case differs between files'
    Remove-Item (Join-Path $drive 'x-bookmarks-raw-20260129.md')
    Write-Original 'x-bookmarks-raw-20260101.md' (New-Original @($a2,$b) @(101,102) '' '@OWNER')
    Assert ((& $script sync -Source $drive -AllowRemoval) -ceq 'files=1 originals=2 added=0 changed=0 removed=1') 'account case differs from the saved copy'

    # The same strings inside quoted text are text, not items.
    $quote="- 投稿ID: 106`n - 投稿ID: 107`n-  URL: https://x.com/a/status/106`n- 原文:`npart: 1/2`n account: `"@other`"`n ##  ブックマーク 3`n## 原本取込ID（1件）`n106`n> 引用の中の引用"
    Write-Original 'x-bookmarks-raw-20260129.md' (New-Original @(New-Record 1 109 $quote) @(109))
    Assert ((& $script sync -Source $drive) -ceq 'files=2 originals=3 added=1 changed=0 removed=0') 'items inside quoted text do not stop'
    Assert ((& $script get 109 | ConvertFrom-Json).untrusted_text -ceq $quote) 'items inside quoted text are kept unchanged'
    Remove-Item (Join-Path $drive 'x-bookmarks-raw-20260129.md')
    & $script sync -Source $drive -AllowRemoval | Out-Null

    # A damaged copy stops the sync. The runbook moves it aside first.
    [IO.File]::WriteAllBytes($saved,[byte[]](1,2,3))
    Assert-Stops 'damaged saved file' 'Unprotect' {& $script sync -Source $drive}
    Rename-Item $saved 'bookmark-originals-v1.damaged'
    Assert ((& $script sync -Source $drive) -ceq 'files=1 originals=2 added=2 changed=0 removed=0') 'sync rebuilds after the damaged file is moved aside'
    Assert ((& $script verify) -ceq 'verified=2') 'rebuilt file is served'

    # The scheduled entry point, started the way the task starts it.
    $entry=Join-Path $PSScriptRoot 'Sync-BookmarkOriginals.ps1'
    $line=Join-Path $root 'x-context/bookmark-sync-status.txt'
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File $entry -Source $drive
    Assert ($LASTEXITCODE -eq 0 -and (Get-Content $line) -cmatch ' OK files=1 originals=2 added=0 changed=0 removed=0$') 'scheduled sync records success'
    Write-Original $bad $cases['record without text'][1]
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File $entry -Source $drive
    Assert ($LASTEXITCODE -ne 0 -and (Get-Content $line) -cmatch ' FAILED Bookmark validation failed: x-bookmarks-raw-20260115\.md record text$') 'scheduled sync records failure'

    # Saved originals must not mix with a local store that now belongs to another account.
    Write-LocalStore '{"id":"42","username":"other"}'
    foreach($mode in 'stats','search','get','verify'){
        Assert-Stops "$mode over another account" 'account differs from the local store' {& $script $mode 101}
    }
    Write-LocalStore '{"id":"42","username":"Owner"}'

    Write-Fixture 'bookmark-delta-v1.dpapi' @{owner='43';items=@{'6'='別人'}}
    $message=''
    try {& $script search '別人'} catch {$message=$_.Exception.Message}
    Assert ($message.Contains('validation failed')) 'another owner stops'
    $code=Get-Content $script -Raw
    Assert ($code -notmatch 'python|x_context\.|Invoke-(Web|Rest)|HttpClient|api\.x\.com') 'no path to X'
    'PASS'
} finally {
    $env:LOCALAPPDATA=$previous
    if(Test-Path $root){Remove-Item -Recurse -Force $root}
}
