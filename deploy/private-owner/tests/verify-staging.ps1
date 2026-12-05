#Requires -Version 7.2
$ErrorActionPreference = 'Stop'
$releaseRoot = Split-Path $PSScriptRoot
. (Join-Path $releaseRoot 'Invoke-MILStaging.ps1')

function Assert-Equal($Actual, $Expected) {
    if ($Actual -cne $Expected) { throw "Expected '$Expected', observed '$Actual'." }
}

$sha = '2' * 40
$health = '{"status":"healthy","database":"healthy","version":"0.16.0"}'
$legacyHealth = '<!doctype html><html><title>Market Intelligence Lab</title><div id="root"></div></html>'
$manifest = @{
    git_sha = $sha
    alembic_revision = 'f01800000001'
    environment = 'staging'
    application_version = '0.16.0'
    frontend_version = '0.16.0'
} | ConvertTo-Json -Compress

Assert-Equal (Test-MILHealthResponse health 200 'application/json' $health $sha) 'accept'
Assert-Equal (Test-MILHealthResponse deployment 200 'application/json' $manifest $sha) 'accept'
Assert-Equal (Test-MILHealthResponse health 200 'application/json' $manifest $sha) 'response_parsing'
Assert-Equal (Test-MILHealthResponse deployment 200 'application/json' $health $sha) 'response_parsing'
Assert-Equal (Test-MILHealthResponse health 200 'text/html' '<html>' $sha) 'response_parsing'
Assert-Equal (Test-MILHealthResponse health 200 'text/html' $legacyHealth $sha) 'response_parsing'
Assert-Equal (Test-MILHealthResponse health 200 'text/html' '<html>Login</html>' $sha -AllowLegacyPrevious) 'response_parsing'
Assert-Equal (Test-MILHealthResponse deployment 200 'text/html' $legacyHealth $sha -AllowLegacyPrevious) 'response_parsing'
Assert-Equal (Test-MILHealthResponse health 200 'application/json' '{oops' $sha) 'response_parsing'
Assert-Equal (Test-MILHealthResponse health 200 'application/json' ($health.Replace('"healthy"', '"degraded"')) $sha) 'application_failure'
Assert-Equal (Test-MILHealthResponse health 500 'application/json' '{}' $sha) 'application_failure'
Assert-Equal (Test-MILHealthResponse health 502 'text/html' '' $sha) 'startup_delay'
foreach ($status in 401, 403) {
    Assert-Equal (Test-MILHealthResponse health $status 'application/json' '{}' $sha) 'authentication_denial'
}
Assert-Equal (Test-MILHealthResponse health 302 'text/html' '' $sha) 'operator_verification'
Assert-Equal (Test-MILHealthResponse deployment 200 'application/json' $manifest ('1' * 40)) 'incorrect_release'
Assert-Equal (Test-MILHealthResponse deployment 200 'application/json' ($manifest.Replace('f018', 'f017')) $sha) 'incorrect_release'
Assert-Equal (Test-MILHealthResponse deployment 200 'application/json' ($manifest.Replace('staging', 'production')) $sha) 'incorrect_release'

Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;

public sealed class MilFixtureHttp : HttpMessageHandler {
    public Queue<HttpResponseMessage> Responses = new Queue<HttpResponseMessage>();
    public List<string> Paths = new List<string>();
    protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellation) {
        if (request.Headers.Contains("Tailscale-User-Login") || request.Headers.Contains("Cookie") ||
            request.Headers.Authorization != null || request.Method != HttpMethod.Get) {
            throw new InvalidOperationException("Unexpected staging verifier credentials or method.");
        }
        Paths.Add(request.RequestUri.AbsolutePath);
        return Task.FromResult(Responses.Dequeue());
    }
}
'@
function Assert-FixtureProbe($FirstBody, $FirstType, $SecondStatus, $ExpectedSha, $Verdict, [switch]$Legacy) {
    $fixtureHttp = [MilFixtureHttp]::new()
    $first = [Net.Http.HttpResponseMessage]::new([Net.HttpStatusCode]::OK)
    $first.Content = [Net.Http.StringContent]::new($FirstBody, [Text.Encoding]::UTF8, $FirstType)
    $fixtureHttp.Responses.Enqueue($first)
    $second = [Net.Http.HttpResponseMessage]::new([Net.HttpStatusCode]$SecondStatus)
    $second.Content = [Net.Http.StringContent]::new($manifest, [Text.Encoding]::UTF8, 'application/json')
    $fixtureHttp.Responses.Enqueue($second)
    $fixtureClient = [Net.Http.HttpClient]::new($fixtureHttp)
    try {
        Assert-Equal (Get-MILExternalResult $fixtureClient 'https://mil.fixture.ts.net:8443' $ExpectedSha -AllowLegacyPrevious:$Legacy) $Verdict
        $paths = if ($Verdict -eq 'response_parsing') { '/health' } else { '/health,/health/deployment' }
        Assert-Equal ($fixtureHttp.Paths -join ',') $paths
    } finally {
        $fixtureClient.Dispose()
    }
}
Assert-FixtureProbe $health 'application/json' 200 $sha 'accept'
Assert-FixtureProbe $legacyHealth 'text/html' 200 $sha 'legacy_previous_health' -Legacy
Assert-FixtureProbe $legacyHealth 'text/html' 200 $sha 'response_parsing'
Assert-FixtureProbe $legacyHealth 'text/html' 200 ('1' * 40) 'incorrect_release' -Legacy
Assert-FixtureProbe $legacyHealth 'text/html' 401 $sha 'authentication_denial' -Legacy

$temporary = Join-Path ([IO.Path]::GetTempPath()) ("mil-staging-tests-" + [guid]::NewGuid())
$null = New-Item -ItemType Directory -Path $temporary
$pathBefore = $env:PATH
try {
    $bin = Join-Path $temporary 'ssh'
    @'
#!/usr/bin/env python3
import json
import os
import sys

args = sys.argv[1:]
assert "-o" in args and "StrictHostKeyChecking=yes" in args
assert "sha256sum --check --strict --status" in args[-1]
mode = "apply" if " apply " in args[-1] else "plan"
legacy = args[-1].endswith(" --legacy-previous-health")

def emit(event, **payload):
    print(json.dumps({"event": event, **payload}), flush=True)

emit("plan", action="replace", origin="https://mil.fixture.ts.net:8443",
     revision="f01800000001", local_readiness="ready", previous_sha="1"*40, candidate_sha="2"*40,
     legacy_previous_health=legacy, previous_containers={"api": "control-mil-stage-api"})
if mode == "apply":
    assert input() == ("legacy_previous_health" if legacy else "accept")
    emit("candidate_ready", git_sha="2"*40)
    if os.environ["MIL_DIRECT_TEST_RESULT"] == "pass":
        assert input() == "accept"
        emit("result", outcome="applied", local=True, external=True)
    else:
        reason = "response_parsing" if legacy else "authentication_denial"
        assert input() == reason
        emit("diagnostics", reason=reason, services={})
        emit("rollback_ready", git_sha="1"*40)
        assert input() == ("legacy_previous_health" if legacy else "accept")
        if legacy:
            emit("result", outcome="rollback_legacy_degraded", local=True, external=False,
                 deployment_identity=True)
        else:
            emit("result", outcome="rolled_back", local=True, external=True)
        sys.exit(1)
'@ | Set-Content -LiteralPath $bin
    chmod 755 $bin
    if ($LASTEXITCODE -ne 0) { throw 'Cannot prepare disposable SSH fixture.' }
    $env:PATH = $temporary + [IO.Path]::PathSeparator + $pathBefore
    $SshHost = 'staging-test'
    $RemoteReleaseRoot = '/fixture/review'
    $Profile = '/fixture/operator.json'
    $StagingOrigin = 'https://mil.fixture.ts.net:8443'
    $ApprovalRef = 'disposable-tests'
    $ApprovedCommit = $sha

    function Get-MILExternalResult {
        param($Client, $Origin, $ExpectedSha, [switch]$AllowLegacyPrevious)
        Assert-Equal $Origin $StagingOrigin
        if ($env:MIL_DIRECT_TEST_RESULT -eq 'legacy') {
            if ($ExpectedSha -eq $sha -and $AllowLegacyPrevious) { throw 'Candidate was exempted.' }
            if ($AllowLegacyPrevious) { return 'legacy_previous_health' }
            return 'response_parsing'
        }
        if ($ExpectedSha -eq $sha -and $env:MIL_DIRECT_TEST_RESULT -eq 'deny') {
            return 'authentication_denial'
        }
        return 'accept'
    }

    $Mode = 'Plan'
    $result = Invoke-MILStaging | Out-String
    if ($result -notmatch '"action":"replace"') { throw "Missing read-only plan." }
    $Mode = 'Apply'
    $env:MIL_DIRECT_TEST_RESULT = 'pass'
    $result = Invoke-MILStaging | Out-String
    if ($result -notmatch '"outcome":"applied"') { throw "Missing accepted staged application." }
    $env:MIL_DIRECT_TEST_RESULT = 'deny'
    $events = [Collections.Generic.List[string]]::new()
    $rejected = $false
    try { Invoke-MILStaging | ForEach-Object { $events.Add($_) } }
    catch { $rejected = $_.Exception.Message -match 'did not complete successfully' }
    if (-not $rejected -or ($events -join ' ') -notmatch '"outcome":"rolled_back"') {
        throw 'External verification failure did not surface the verified rollback.'
    }
    $Mode = 'Plan'
    $LegacyPreviousHealth = $true
    $env:MIL_DIRECT_TEST_RESULT = 'legacy'
    $result = Invoke-MILStaging | Out-String
    if ($result -notmatch 'control-mil-stage-api' -or $result -notmatch 'legacy_previous_health') {
        throw 'Missing read-only legacy staging plan.'
    }
    $Mode = 'Apply'
    $events.Clear()
    $rejected = $false
    try { Invoke-MILStaging | ForEach-Object { $events.Add($_) } }
    catch { $rejected = $_.Exception.Message -match 'did not complete successfully' }
    if (-not $rejected -or ($events -join ' ') -notmatch '"outcome":"rollback_legacy_degraded"') {
        throw 'HTML candidate failure did not surface a degraded rollback.'
    }
    Write-Output 'PowerShell response contracts, failure classifications, Plan and Apply rollback protocol passed.'
} finally {
    $env:PATH = $pathBefore
    Remove-Item Env:MIL_DIRECT_TEST_RESULT -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $temporary -Recurse -Force
}
