param(
    [string]$Python = 'python',
    [string]$OutDir = ''
)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
if (-not $OutDir) { $OutDir = Join-Path 'student_results' ('rerun_' + (Get-Date -Format 'yyyyMMdd_HHmmss')) }
if (Test-Path -LiteralPath $OutDir) { throw 'Choose an output directory that does not already exist.' }
New-Item -ItemType Directory -Path $OutDir | Out-Null
function Invoke-Python([string[]]$CommandArgs) {
    & $Python @CommandArgs
    if ($LASTEXITCODE -ne 0) { throw "Python command failed with exit code $LASTEXITCODE" }
}
Invoke-Python -CommandArgs @('-B', 'experiments/course_t2/replay.py', 'quickstart', '--out', (Join-Path $OutDir 'quickstart'))
Invoke-Python -CommandArgs @('-B', 'experiments/course_t2/replay.py', 'baseline', '--out', (Join-Path $OutDir 'baseline'))
Invoke-Python -CommandArgs @('-B', 'experiments/course_t2/replay.py', 'compare', '--impl', './my_method.py', '--out', (Join-Path $OutDir 'compare'))
Invoke-Python -CommandArgs @('-B', 'experiments/course_t2/replay.py', 'compare', '--impl', './my_method_uncached.py', '--out', (Join-Path $OutDir 'compare_disabled'))
$UnittestCode = @'
import pathlib, sys, unittest
suite = unittest.defaultTestLoader.discover("tests", pattern="test_student_method.py")
with open(sys.argv[1], "w", encoding="utf-8") as log:
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
print(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"), end="")
raise SystemExit(0 if result.wasSuccessful() else 1)
'@
Invoke-Python -CommandArgs @('-B', '-c', $UnittestCode, (Join-Path $OutDir 'unittest.log'))
Invoke-Python -CommandArgs @('-B', 'scripts/check_configs.py', '--out', (Join-Path $OutDir 'checks/configs.json'))
Invoke-Python -CommandArgs @('-B', 'scripts/check_coverage.py', '--out', (Join-Path $OutDir 'checks/coverage.json'))
Invoke-Python -CommandArgs @('-B', 'scripts/student_analysis_v2.py', '--no-figures', '--out', (Join-Path $OutDir 'analysis'), '--compare', (Join-Path $OutDir 'compare/per_group.json'))
Write-Output "All public checks completed. Results: $OutDir"
} finally {
    Pop-Location
}
