$ErrorActionPreference = 'Stop'
$runtime = Join-Path $PSScriptRoot 'runtime'
New-Item -ItemType Directory -Force $runtime | Out-Null
Write-Host 'Create a free personal API key at https://publish.buffer.com/settings/api'
Write-Host 'Paste it below. Input is hidden; it is encrypted with Windows DPAPI for your Windows account.'
$secret = Read-Host 'Buffer API key' -AsSecureString
$secret | ConvertFrom-SecureString | Set-Content -LiteralPath (Join-Path $runtime 'buffer.secret')
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
try {
  $env:BUFFER_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
  $env:PYTHONPATH = Join-Path $PSScriptRoot '..\..\.deps'
  python (Join-Path $PSScriptRoot 'configure.py')
  if ($LASTEXITCODE -ne 0) { throw 'Account verification failed. Publishing remains disabled.' }
} finally {
  [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
  Remove-Item Env:BUFFER_API_KEY -ErrorAction SilentlyContinue
}
