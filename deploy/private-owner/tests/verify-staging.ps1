#Requires -Version 7.2
$ErrorActionPreference = 'Stop'
$releaseRoot = Split-Path $PSScriptRoot
. (Join-Path $releaseRoot 'Invoke-MILStaging.ps1')

function Assert-Equal($Actual, $Expected) {
    if ($Actual -cne $Expected) { throw "Expected '$Expected', observed '$Actual'." }
}

$sha = '2' * 40
$health = '{"status":"healthy","database":"healthy","version":"0.16.0"}'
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
$fixtureHttp = [MilFixtureHttp]::new()
foreach ($body in @($health, $manifest)) {
    $response = [Net.Http.HttpResponseMessage]::new([Net.HttpStatusCode]::OK)
    $response.Content = [Net.Http.StringContent]::new($body, [Text.Encoding]::UTF8, 'application/json')
    $fixtureHttp.Responses.Enqueue($response)
}
$fixtureClient = [Net.Http.HttpClient]::new($fixtureHttp)
try {
    Assert-Equal (Get-MILExternalResult $fixtureClient 'https://mil.fixture.ts.net:8443' $sha) 'accept'
    Assert-Equal ($fixtureHttp.Paths -join ',') '/health,/health/deployment'
} finally {
    $fixtureClient.Dispose()
}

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

def emit(event, **payload):
    print(json.dumps({"event": event, **payload}), flush=True)

emit("plan", action="replace", origin="https://mil.fixture.ts.net:8443",
     revision="f01800000001", local_readiness="ready", previous_sha="1"*40, candidate_sha="2"*40)
if mode == "apply":
    assert input() == "accept"
    emit("candidate_ready", git_sha="2"*40)
    if os.environ["MIL_DIRECT_TEST_RESULT"] == "pass":
        assert input() == "accept"
        emit("result", outcome="applied", local=True, external=True)
    else:
        assert input() == "authentication_denial"
        emit("diagnostics", reason="authentication_denial", services={})
        emit("rollback_ready", git_sha="1"*40)
        assert input() == "accept"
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

    function Get-MILExternalResult($Client, $Origin, $ExpectedSha) {
        Assert-Equal $Origin $StagingOrigin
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
    Write-Output 'PowerShell response contracts, failure classifications, Plan and Apply rollback protocol passed.'
} finally {
    $env:PATH = $pathBefore
    Remove-Item Env:MIL_DIRECT_TEST_RESULT -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $temporary -Recurse -Force
}
