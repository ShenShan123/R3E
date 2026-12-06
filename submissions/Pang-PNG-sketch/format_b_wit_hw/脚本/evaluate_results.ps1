param(
    [Parameter(Mandatory = $true)]
    [string]$ArtifactDir,
    [Parameter(Mandatory = $true)]
    [string]$OutFile
)

# Offline-only evaluation.  This table is never supplied to Tarsel or Wit-HW.
$truth = @{
    'alu_1'     = @{ file = 'alu_buggy_1.v';                    lines = @(12, 13) }
    'alu_2'     = @{ file = 'alu_buggy_2.v';                    lines = @(22) }
    'alu_3'     = @{ file = 'alu_buggy_3.v';                    lines = @(26) }
    'alu_4'     = @{ file = 'alu_buggy_4.v';                    lines = @(32) }
    'counter-1' = @{ file = 'first_counter_overflow_buggy_1.v'; lines = @(44) }
    'counter-2' = @{ file = 'first_counter_overflow_buggy_2.v'; lines = @(50) }
    'counter-3' = @{ file = 'first_counter_overflow_buggy_3.v'; lines = @(39) }
    'fsm_16-1'  = @{ file = 'fsm_16_buggy_1.v';                 lines = @(79) }
    'fsm_16-2'  = @{ file = 'fsm_16_buggy_2.v';                 lines = @(101) }
    'fsm_16-3'  = @{ file = 'fsm_16_buggy_3.v';                 lines = @(88) }
}

function Get-CoveredLines([string]$RankLine) {
    $covered = @()
    if ($RankLine -match '\|l: (\d+)') { $covered += [int]$Matches[1] }
    if ($RankLine -match '\|S: ([^|]+)') {
        foreach ($token in ($Matches[1].Trim() -split ',')) {
            if ($token -match '^(\d+)-(\d+)$') {
                $covered += ([int]$Matches[1]..[int]$Matches[2])
            } elseif ($token -match '^\d+$') {
                $covered += [int]$token
            }
        }
    }
    return $covered | Select-Object -Unique
}

function Get-FirstHit([string]$Path, [hashtable]$CaseTruth) {
    $hits = @()
    foreach ($line in Get-Content $Path) {
        if ($line -match '^Rank (\d+) .*\|f: ([^ ]+) ') {
            $rank = [int]$Matches[1]
            $file = $Matches[2]
            $covered = Get-CoveredLines $line
            if ($file -eq $CaseTruth.file -and
                @($covered | Where-Object { $CaseTruth.lines -contains $_ }).Count -gt 0) {
                $hits += $rank
            }
        }
    }
    if ($hits.Count -eq 0) { return $null }
    return ($hits | Sort-Object | Select-Object -First 1)
}

$status = Import-Csv (Join-Path $ArtifactDir 'status.tsv') -Delimiter "`t"
$rows = @()
foreach ($caseId in ($truth.Keys | Sort-Object)) {
    foreach ($algorithm in @('tarsel', 'wit_hw')) {
        $rankFile = if ($algorithm -eq 'tarsel') {
            Join-Path $ArtifactDir "tarsel/$caseId.log"
        } else {
            Join-Path $ArtifactDir "withw/$caseId/result.txt"
        }
        $run = $status | Where-Object { $_.algorithm -eq $algorithm -and $_.case_id -eq $caseId }
        $first = Get-FirstHit $rankFile $truth[$caseId]
        $rows += [pscustomobject]@{
            case_id = $caseId
            algorithm = $algorithm
            truth_file = $truth[$caseId].file
            truth_lines = ($truth[$caseId].lines -join ',')
            first_hit_rank = if ($null -eq $first) { 'none' } else { $first }
            top1 = if ($first -eq 1) { 'yes' } else { 'no' }
            top5 = if ($null -ne $first -and $first -le 5) { 'yes' } else { 'no' }
            status = $run.status
            elapsed_seconds = $run.elapsed_seconds
        }
    }
}

$lines = [System.Collections.Generic.List[string]]::new()
$lines.Add('# Rebuilt localisation results')
$lines.Add('')
$lines.Add('| case_id | algorithm | truth line(s) | first hit | Top-1 | Top-5 | status | seconds |')
$lines.Add('|---|---|---|---:|---|---|---|---:|')
foreach ($row in $rows | Sort-Object case_id, algorithm) {
    $lines.Add("| $($row.case_id) | $($row.algorithm) | $($row.truth_lines) | $($row.first_hit_rank) | $($row.top1) | $($row.top5) | $($row.status) | $($row.elapsed_seconds) |")
}
$lines.Add('')
$lines.Add('| algorithm | Top-1 | Top-5 | success | timeout | error | mean seconds |')
$lines.Add('|---|---:|---:|---:|---:|---:|---:|')
foreach ($group in $rows | Group-Object algorithm) {
    $g = $group.Group
    $top1 = @($g | Where-Object top1 -eq 'yes').Count
    $top5 = @($g | Where-Object top5 -eq 'yes').Count
    $success = @($g | Where-Object status -eq 'success').Count
    $timeout = @($g | Where-Object status -eq 'timeout').Count
    $error = @($g | Where-Object status -eq 'error').Count
    $mean = [math]::Round(($g.elapsed_seconds | Measure-Object -Average).Average, 2)
    $lines.Add("| $($group.Name) | $top1/$($g.Count) | $top5/$($g.Count) | $success | $timeout | $error | $mean |")
}

$outDir = Split-Path -Parent $OutFile
New-Item -ItemType Directory -Path $outDir -Force | Out-Null
$lines | Set-Content -Path $OutFile -Encoding utf8
Write-Host "Wrote $OutFile"
