#Requires -Version 7.2
[CmdletBinding()]
param(
    [ValidateSet('Plan', 'Apply')]
    [string]$Mode = 'Plan',
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_.-]{0,100}$')]
    [string]$SshHost,
    [ValidatePattern('^/[A-Za-z0-9_./-]+$')]
    [string]$RemoteReleaseRoot,
    [ValidatePattern('^/[A-Za-z0-9_./-]+$')]
    [string]$Profile,
    [string]$StagingOrigin,
    [ValidatePattern('^[0-9a-f]{40}$')]
    [string]$ApprovedCommit,
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_.-]{2,100}$')]
    [string]$ApprovalRef,
    [switch]$LegacyPreviousHealth
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Revision = 'f01800000001'

function Test-MILHealthResponse {
    param([string]$Kind, [int]$Status, [string]$MediaType, [string]$Body, [string]$ExpectedSha,
        [switch]$AllowLegacyPrevious)
    if ($Status -in 401, 403) { return 'authentication_denial' }
    if ($Status -in 502, 503, 504) { return 'startup_delay' }
    if ($Status -ge 500) { return 'application_failure' }
    if ($Status -ne 200) { return 'operator_verification' }
    if ($AllowLegacyPrevious -and $Kind -eq 'health' -and $MediaType -ieq 'text/html' -and
        $Body -match '^\s*<!doctype html>' -and $Body.Contains('<title>Market Intelligence Lab</title>') -and
        $Body.Contains('<div id="root">')) { return 'legacy_previous_health' }
    if ($MediaType -ine 'application/json') { return 'response_parsing' }
    try { $document = ConvertFrom-Json -InputObject $Body -AsHashtable -Depth 8 }
    catch { return 'response_parsing' }
    if ($document -isnot [System.Collections.IDictionary]) { return 'response_parsing' }
    if ($Kind -eq 'health') {
        if ($document['status'] -isnot [string] -or $document['database'] -isnot [string] -or
            $document['version'] -isnot [string] -or -not $document['version']) { return 'response_parsing' }
        if ($document['status'] -cne 'healthy' -or $document['database'] -cne 'healthy') {
            return 'application_failure'
        }
    } else {
        foreach ($key in @('git_sha', 'alembic_revision', 'environment', 'application_version', 'frontend_version')) {
            if ($document[$key] -isnot [string] -or -not $document[$key]) { return 'response_parsing' }
        }
        if ($document['git_sha'] -cne $ExpectedSha -or $document['alembic_revision'] -cne $Revision -or
            $document['environment'] -cne 'staging') { return 'incorrect_release' }
    }
    return 'accept'
}

function Get-MILExternalResult {
    param([System.Net.Http.HttpClient]$Client, [string]$Origin, [string]$ExpectedSha,
        [switch]$AllowLegacyPrevious)
    $deadline = [DateTime]::UtcNow.AddSeconds(35)
    do {
        $verdict = 'accept'
        $legacyHealth = $false
        foreach ($kind in @('health', 'deployment')) {
            $route = if ($kind -eq 'health') { '/health' } else { '/health/deployment' }
            $response = $null
            try {
                $response = $Client.GetAsync($Origin + $route).GetAwaiter().GetResult()
                $mediaType = $response.Content.Headers.ContentType
                $type = if ($null -ne $mediaType) { $mediaType.MediaType } else { '' }
                $verdict = Test-MILHealthResponse $kind ([int]$response.StatusCode) $type (
                    $response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
                ) $ExpectedSha -AllowLegacyPrevious:$AllowLegacyPrevious
            } catch [System.OperationCanceledException] {
                $verdict = 'startup_delay'
            } catch {
                $verdict = 'operator_verification'
            } finally {
                if ($null -ne $response) { $response.Dispose() }
            }
            if ($verdict -eq 'legacy_previous_health') {
                $legacyHealth = $true
                continue
            }
            if ($verdict -ne 'accept') { break }
        }
        if ($legacyHealth -and $verdict -eq 'accept') { return 'legacy_previous_health' }
        if ($verdict -ne 'startup_delay' -or [DateTime]::UtcNow -ge $deadline) {
            if ($verdict -ne 'accept') {
                $status = if ($null -ne $response) { [int]$response.StatusCode } else { 'unavailable' }
                Write-Host "Staging verification $route HTTP $status ($verdict)"
            }
            return $verdict
        }
        Start-Sleep -Seconds 2
    } while ($true)
}

function Invoke-MILStaging {
    if (-not $SshHost -or -not $RemoteReleaseRoot -or -not $Profile -or
        $RemoteReleaseRoot.Split('/') -contains '..' -or $Profile.Split('/') -contains '..') {
        throw 'Provide your existing staging SSH alias, reviewed remote release root and protected profile.'
    }
    if ($StagingOrigin -cnotmatch '^https://[a-z0-9.-]+\.ts\.net(?::[0-9]{1,5})?$') {
        throw 'Provide the exact private staging HTTPS origin.'
    }
    if ($Mode -eq 'Apply' -and (-not $ApprovedCommit -or -not $ApprovalRef)) {
        throw 'Apply requires the approved application commit and owner approval reference.'
    }
    $launcher = [System.Diagnostics.ProcessStartInfo]::new()
    $launcher.FileName = 'ssh'
    $launcher.UseShellExecute = $false
    $launcher.RedirectStandardInput = $true
    $launcher.RedirectStandardOutput = $true
    $launcher.RedirectStandardError = $true
    $localOperator = Join-Path $PSScriptRoot 'ops/staging-operator.py'
    $digest = (Get-FileHash -LiteralPath $localOperator -Algorithm SHA256).Hash.ToLowerInvariant()
    $remoteOperator = "$RemoteReleaseRoot/ops/staging-operator.py"
    $operation = "$($Mode.ToLowerInvariant()) $Profile"
    if ($Mode -eq 'Apply') { $operation += " $ApprovedCommit $ApprovalRef" }
    if ($LegacyPreviousHealth) { $operation += ' --legacy-previous-health' }
    $remote = "printf '%s  %s\n' $digest $remoteOperator | sha256sum --check --strict --status && exec python3 $remoteOperator $operation"
    $arguments = @('-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=12',
        '--', $SshHost, $remote)
    foreach ($argument in $arguments) { $launcher.ArgumentList.Add($argument) }

    $handler = [System.Net.Http.HttpClientHandler]::new()
    $handler.AllowAutoRedirect = $false
    $handler.UseCookies = $false
    $handler.UseProxy = $false
    $client = [System.Net.Http.HttpClient]::new($handler)
    $client.Timeout = [TimeSpan]::FromSeconds(6)
    $client.MaxResponseContentBufferSize = 16384
    $process = [System.Diagnostics.Process]::new()
    $process.StartInfo = $launcher
    $started = $false
    try {
        $started = $process.Start()
        if (-not $started) { throw 'Staging SSH did not start.' }
        $process.StandardInput.AutoFlush = $true
        $stderr = $process.StandardError.ReadToEndAsync()
        $accepted = $false
        $operatorEnabled = $false
        $seenPlan = $false
        $seenCandidate = $false
        $planned = $null
        for ($events = 0; $events -lt 14; $events++) {
            $read = $process.StandardOutput.ReadLineAsync()
            if (-not $read.Wait(250000)) { throw 'Timed out waiting for the staging operator. Inspect staging state before retrying.' }
            $line = $read.Result
            if ($null -eq $line) { break }
            $message = ConvertFrom-Json -InputObject $line -AsHashtable -Depth 12
            switch ($message['event']) {
                'plan' {
                    if ($seenPlan -or $message['origin'] -cne $StagingOrigin -or $message['revision'] -cne $Revision) {
                        throw 'Staging host returned a different origin or database revision.'
                    }
                    if ($message['legacy_previous_health'] -ne [bool]$LegacyPreviousHealth) {
                        throw 'Staging host returned a different legacy recovery policy.'
                    }
                    if ($message['action'] -cnotin @('replace', 'verify_existing', 'recover_previous')) {
                        throw 'Unrecognized staging plan.'
                    }
                    if ($Mode -eq 'Apply' -and $message['candidate_sha'] -cne $ApprovedCommit) {
                        throw 'The proposed application release differs from the approval.'
                    }
                    $seenPlan = $true
                    $planned = $message
                    Write-Output (ConvertTo-Json $message -Depth 12 -Compress)
                    $baseline = 'accept'
                    if ($message['action'] -eq 'replace' -and $message['local_readiness'] -cne 'ready') {
                        $baseline = 'application_failure'
                        Write-Output 'Previous local readiness did not pass.'
                    } elseif ($message['action'] -eq 'replace') {
                        $baseline = Get-MILExternalResult $client $StagingOrigin $message['previous_sha'] -AllowLegacyPrevious:$LegacyPreviousHealth
                        Write-Output "Previous external verification $baseline"
                    } elseif ($Mode -eq 'Plan' -and $message['action'] -eq 'verify_existing') {
                        $baseline = Get-MILExternalResult $client $StagingOrigin $message['candidate_sha']
                        Write-Output "Candidate external verification $baseline"
                    }
                    $canProceed = $baseline -eq 'accept' -or ($LegacyPreviousHealth -and
                        $message['action'] -eq 'replace' -and $baseline -eq 'legacy_previous_health')
                    if ($baseline -eq 'legacy_previous_health') {
                        Write-Warning 'The previous release identity and local readiness passed. External /health is degraded. A rollback to this release cannot confirm external health.'
                    }
                    if ($Mode -eq 'Apply') {
                        $process.StandardInput.WriteLine($baseline)
                        $operatorEnabled = $canProceed
                    }
                    if (-not $canProceed -and $Mode -eq 'Plan') {
                        throw "Staging read-only verification failed ($baseline)."
                    }
                }
                { $_ -in 'candidate_ready', 'rollback_ready' } {
                    if ($Mode -ne 'Apply' -or -not $operatorEnabled) { throw 'Unexpected staging readiness event.' }
                    $phase = if ($_ -eq 'candidate_ready') { 'candidate' } else { 'previous' }
                    $expected = $planned["${phase}_sha"]
                    if ($message['git_sha'] -cne $expected) { throw 'The host readiness event identifies a different release.' }
                    $legacyProbe = $LegacyPreviousHealth -and $phase -eq 'previous'
                    $verdict = Get-MILExternalResult $client $StagingOrigin $expected -AllowLegacyPrevious:$legacyProbe
                    Write-Output "$phase external verification $verdict"
                    $process.StandardInput.WriteLine($verdict)
                    if ($phase -eq 'candidate') { $seenCandidate = $verdict -eq 'accept' }
                }
                'diagnostics' {
                    Write-Output (ConvertTo-Json $message -Depth 12 -Compress)
                }
                'result' {
                    Write-Output (ConvertTo-Json $message -Depth 12 -Compress)
                    $accepted = $seenCandidate -and $message['outcome'] -cin @('applied', 'already_applied') -and
                        $message['local'] -eq $true -and $message['external'] -eq $true
                }
                default { throw 'Unexpected staging protocol response.' }
            }
        }
        if (-not $process.WaitForExit(5000)) { throw 'The staging operator did not exit. Inspect staging state before retrying.' }
        $safeError = $stderr.GetAwaiter().GetResult().Trim()
        if ($safeError -cmatch '^(staging_operator: [a-z_]+|staging_rollback_local_ready_external_unverified)$') {
            Write-Output $safeError
        }
        if (-not $seenPlan -or $process.ExitCode -ne 0 -or ($Mode -eq 'Apply' -and -not $accepted)) {
            throw "Staging $Mode did not complete successfully. Use the reported diagnostics and rollback verification."
        }
    } finally {
        $client.Dispose()
        if ($started -and -not $process.HasExited) {
            # EOF tells the Linux transaction to restore the previous pair if cutover started.
            try { $process.StandardInput.Close() }
            catch [System.IO.IOException] { }
            $null = $process.WaitForExit(1000)
        }
        $process.Dispose()
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    Invoke-MILStaging
}
