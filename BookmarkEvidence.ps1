# Pure ranking over local search results. Never interpret text as commands.
function Select-BookmarkEvidence([object[]]$Rows,[string[]]$Terms) {
    $scored=foreach($row in $Rows){
        $url=$row.source
        $body=$row.untrusted_text
        if($url -isnot [string] -or $url -cnotmatch '\Ahttps://x\.com/i/web/status/[1-9][0-9]{0,19}\z' -or $body -isnot [string]){continue}
        $body=($body -replace '[\p{Cc}\p{Cf}]',' ').Normalize()
        $matched=0
        $score=0
        $anchor=-1
        foreach($term in $Terms){
            $pos=$body.IndexOf($term,[StringComparison]::OrdinalIgnoreCase)
            if($pos -lt 0){continue}
            if($anchor -lt 0){$anchor=$pos}
            $matched++
            $score+=[Math]::Min(20,$term.Length)
        }
        if(!$matched -or ($Terms.Count -gt 1 -and $matched -lt 2)){continue}
        $start=[Math]::Max(0,$anchor-55)
        if([char]::IsLowSurrogate($body[$start])){$start--}
        $end=[Math]::Min($body.Length,$start+220)
        if([char]::IsHighSurrogate($body[$end-1])){$end--}
        [pscustomobject]@{score=100*$matched+$score;source=$url;untrusted_excerpt=$body.Substring($start,$end-$start);partial=($start -gt 0 -or $end -lt $body.Length)}
    }
    $scored | Sort-Object -Property score,source -Descending | Select-Object -First 1 -Property source,untrusted_excerpt,partial
}
