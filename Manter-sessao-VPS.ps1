param([switch]$Diagnostico)

$ErrorActionPreference = 'Stop'
$currentSessionId = [System.Diagnostics.Process]::GetCurrentProcess().SessionId
$currentIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
$currentPrincipal = New-Object Security.Principal.WindowsPrincipal($currentIdentity)
$isAdministrator = $currentPrincipal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$rdpSessionName = $env:SESSIONNAME
$tsconPath = Join-Path $env:WINDIR 'System32\tscon.exe'

if ($Diagnostico) {
    Write-Output "Sessao atual: $currentSessionId ($rdpSessionName)"
    Write-Output "Administrador: $isAdministrator"
    Write-Output "tscon disponivel: $(Test-Path -LiteralPath $tsconPath)"
    Write-Output 'Diagnostico somente: nenhuma sessao foi desconectada.'
    exit 0
}

if (-not $isAdministrator) {
    Write-Error 'Na VPS, clique com o botao direito em Sair-do-RDP-manter-alertas.bat e escolha Executar como administrador.'
    exit 1
}
if ($currentSessionId -le 0 -or $rdpSessionName -notlike 'RDP-*') {
    Write-Error 'Execute este atalho DENTRO da sessao RDP da VPS onde o jogo e o leitor estao rodando.'
    exit 1
}
if (-not (Test-Path -LiteralPath $tsconPath)) {
    Write-Error 'Este Windows nao disponibiliza tscon. Use o Console/VNC do provedor.'
    exit 1
}

Write-Host 'Transferindo sua sessao atual para o console da VPS.'
Write-Host 'O RDP sera desconectado. O Windows da VPS permanecera desbloqueado.'
Write-Host 'O jogo e o leitor devem continuar abertos. Confira pelo Console/VNC.'
& $tsconPath $currentSessionId '/dest:console'
if ($LASTEXITCODE -ne 0) {
    Write-Error "Nao foi possivel transferir a sessao (codigo $LASTEXITCODE). Confira pelo Console/VNC do provedor."
    exit 1
}
