#Requires -Version 7.2
[CmdletBinding()]
param(
    [ValidateSet('Validate', 'Preflight', 'Stage', 'Deploy', 'Rollback')]
    [string]$Mode = 'Validate',
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_.-]{0,100}$')]
    [string]$SshHost,
    [ValidatePattern('^/[A-Za-z0-9_./-]+$')]
    [string]$RemoteReleaseRoot,
    [ValidatePattern('^/[A-Za-z0-9_./-]+$')]
    [string]$Profile,
    [ValidatePattern('^/[A-Za-z0-9_./-]+$')]
    [string]$Snapshot,
    [ValidatePattern('^[0-9a-f]{40}$')]
    [string]$ApprovedCommit,
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_.-]{2,100}$')]
    [string]$ApprovalRef,
    [ValidateSet('f01700000001', 'f01800000001')]
    [string]$ExpectedRevision = 'f01700000001',
    [string]$OwnerOrigin,
    [string]$EdgeSocketPath,
    [switch]$LocalStage
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$release = Get-Content -LiteralPath (Join-Path $root 'Release.json') -Raw |
    ConvertFrom-Json -AsHashtable
$manifest = Join-Path $root 'CHECKSUMS.sha256'
$seen = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
foreach ($line in [System.IO.File]::ReadLines($manifest)) {
    if ($line -cnotmatch '^([0-9a-f]{64})  ([A-Za-z0-9_.@+()/-]+)$') {
        throw 'Invalid checksum manifest entry.'
    }
    $expected = $Matches[1]
    $relative = $Matches[2]
    if ($relative.StartsWith('/') -or ($relative.Split('/') -contains '..') -or
        ($relative.Split('/') -contains '.') -or -not $seen.Add($relative)) {
        throw "Unsafe or duplicate manifest path $relative."
    }
    $file = Get-Item -LiteralPath (Join-Path $root $relative) -Force
    if ($file.PSIsContainer -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Expected a regular file at $relative."
    }
    if ((Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash -ine $expected) {
        throw "Checksum mismatch for $relative."
    }
}
$expectedFiles = @(
    'Release.json', 'Invoke-MILRelease.ps1', 'Invoke-MILPreflight.ps1', 'START-HERE.md', 'ops/run.sh',
    'ops/common.sh', 'ops/stage.sh', 'ops/deployment.sh', 'ops/recovery.sh', 'ops/stage-check.py',
    'ops/stage-edge.py', 'source/deploy/compose.tailnet-owner.yaml',
    'Invoke-MILStaging.ps1', 'ops/staging-operator.py',
    'images/mil-images.tar.gz', 'source/deploy/compose.production.yaml',
    'source/migrations/versions/f01600000001_investor_ideas.py',
    'source/migrations/versions/f01700000001_durable_idea_provenance.py',
    'source/migrations/versions/f01800000001_protect_investor_idea_tables.py'
)
foreach ($required in $expectedFiles) {
    if (-not $seen.Contains($required)) { throw "Manifest omitted $required." }
}
foreach ($entry in Get-ChildItem -LiteralPath $root -Recurse -Force) {
    if ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'The release must be extracted as ordinary files and directories.'
    }
    if ($entry.PSIsContainer) { continue }
    $relative = [IO.Path]::GetRelativePath($root, $entry.FullName).Replace('\', '/')
    if ($relative -cne 'CHECKSUMS.sha256' -and -not $seen.Contains($relative)) {
        throw "Unexpected file $relative. Keep host settings outside the release directory."
    }
}
Write-Output "Validated $($seen.Count) files for $($release.commit)."
if ($Mode -eq 'Validate') { return }
if ($Mode -eq 'Preflight') {
    if (-not $SshHost -or $LocalStage) { throw 'Provide the existing VM SSH alias for preflight.' }
    $preflight = @{ SshTarget = $SshHost; ExpectedRevision = $ExpectedRevision }
    if ($Snapshot) { $preflight.SnapshotDir = $Snapshot }
    if ($OwnerOrigin) { $preflight.OwnerOrigin = $OwnerOrigin }
    if ($EdgeSocketPath) { $preflight.EdgeSocketPath = $EdgeSocketPath }
    & (Join-Path $root 'Invoke-MILPreflight.ps1') @preflight
    return
}

if ($LocalStage) {
    if ($Mode -ne 'Stage' -or -not $IsLinux -or $SshHost) {
        throw '-LocalStage is for the disposable stage on a Linux Docker host.'
    }
    & bash (Join-Path $root 'ops/run.sh') stage
    if ($LASTEXITCODE -ne 0) { throw "Stage exited $LASTEXITCODE." }
    return
}
if (-not $SshHost -or -not $RemoteReleaseRoot) {
    throw 'Provide an explicit SSH alias and the path to this verified release on that host.'
}
foreach ($serverPath in @($RemoteReleaseRoot, $Profile, $Snapshot)) {
    if ($serverPath -and $serverPath.Split('/') -contains '..') {
        throw 'Remote paths must not contain parent-directory components.'
    }
}
if ($Mode -in 'Deploy', 'Rollback') {
    if ($ApprovedCommit -cne $release.commit -or -not $ApprovalRef -or -not $Profile) {
        throw 'A separate owner approval reference, the exact source SHA and the host profile are required.'
    }
}
if ($Mode -eq 'Rollback' -and -not $Snapshot) {
    throw 'Rollback requires the verified backup directory and a separate recovery target.'
}
if ($Mode -eq 'Stage') {
    $remoteArguments = @('stage')
} elseif ($Mode -eq 'Deploy') {
    $remoteArguments = @('deploy', $Profile, $ApprovedCommit, $ApprovalRef)
} else {
    $remoteArguments = @('rollback', $Profile, $ApprovedCommit, $ApprovalRef, $Snapshot)
}
& ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -- $SshHost bash "$RemoteReleaseRoot/ops/run.sh" @remoteArguments
if ($LASTEXITCODE -ne 0) { throw "Remote $Mode exited $LASTEXITCODE." }
