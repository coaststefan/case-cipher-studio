$ErrorActionPreference = 'Stop'
$runtime = Join-Path $PSScriptRoot 'runtime'
New-Item -ItemType Directory -Force $runtime | Out-Null
Write-Host 'Create a free personal API key at https://publish.buffer.com/settings/api'
Write-Host 'Paste it below. Input is hidden; it is encrypted with Windows DPAPI for your Windows account.'
$secret = Read-Host 'Buffer API key' -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
try {
  $env:BUFFER_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
  if ($env:BUFFER_API_KEY.Length -lt 16 -or $env:BUFFER_API_KEY -match '[^\x21-\x7E]') {
    throw 'The pasted value is not a valid API-key format. Use right-click Paste; do not type Ctrl+V into this hidden prompt.'
  }
  $env:PYTHONPATH = Join-Path $PSScriptRoot '..\..\.deps'
  python (Join-Path $PSScriptRoot 'configure.py')
  if ($LASTEXITCODE -ne 0) { throw 'Account verification failed. Publishing remains disabled.' }
  $secret | ConvertFrom-SecureString | Set-Content -LiteralPath (Join-Path $runtime 'buffer.secret')
} finally {
  [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
  Remove-Item Env:BUFFER_API_KEY -ErrorAction SilentlyContinue
}
