param([ValidateSet('run','generate','report','inspect','smoke','status')][string]$Command = 'run')
$ErrorActionPreference = 'Stop'
$runtime = Join-Path $PSScriptRoot 'runtime'
$env:PYTHONPATH = Join-Path $PSScriptRoot '..\..\.deps'
$secretPath = Join-Path $runtime 'buffer.secret'
$ptr = [IntPtr]::Zero
try {
  if (Test-Path -LiteralPath $secretPath) {
    $secret = (Get-Content -LiteralPath $secretPath -Raw).Trim() | ConvertTo-SecureString
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
    $env:BUFFER_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
  }
  python (Join-Path $PSScriptRoot 'engine.py') $Command
  $workerExit = $LASTEXITCODE
} finally {
  if ($ptr -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
  Remove-Item Env:BUFFER_API_KEY -ErrorAction SilentlyContinue
}
exit $workerExit
