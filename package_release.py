"""Package the portable PyInstaller build using an explicit file allowlist."""
from pathlib import Path
import zipfile
import shutil

root = Path(__file__).resolve().parent
app = root / 'release' / 'ExordionLogReader'
assert (app / 'ExordionLogReader.exe').is_file(), 'Build the executable first.'
(app / 'Iniciar.bat').write_bytes(
    b'@echo off\r\ncd /d "%~dp0"\r\npowershell -NoProfile -Command "Start-Process -FilePath \'./ExordionLogReader.exe\' -WindowStyle Hidden"\r\n'
)
(app / 'LEIA-ME.txt').write_text('''LEITOR DO SERVER LOG - EXORDION (Windows 10/11, 64 bits)

1. Extraia TODA a pasta do ZIP. Nao execute dentro do ZIP.
2. Abra Iniciar.bat. Python, bibliotecas e modelos OCR ja estao incluidos.
3. Deixe o jogo aberto, sem minimizar, na aba Server Log.
4. Escolha a janela e clique em Selecionar area.
   Em maquinas virtuais ou se a captura grafica falhar, marque Modo VM / tela.
5. Em Alertas, configure o webhook do Discord ou os dados WhatsApp/Twilio.
   Habilite o canal, salve e envie um teste.
6. Clique em Iniciar leitura e aguarde Server Log reconhecido.
   Restaurar Server Log vem marcado: se Default ficar branco apos reconnect,
   o leitor confirma duas vezes e clica somente na aba Server Log do jogo.
   Mantenha Default e Server Log visiveis, sem janelas cobrindo essas abas.
   A leitura de mensagens aguarda confirmar que Server Log ficou selecionado.
   Para usar Default manualmente, desmarque a opcao antes de iniciar.
7. Para usar a VPS com seu computador desligado, consulte VPS-24h.txt.

Gatilhos: Boss Raid, Elite Raid e transferred (maiusculas ou minusculas).
Apenas o alerta mais recente de cada leitura e enviado, com o texto reconhecido
completo. Mensagens antigas visiveis ao iniciar nao disparam alertas.
O alerta mostra somente o servidor entre parenteses no titulo da janela, como
Celesta. O Discord destaca [Elite Raid] em negrito com faixa verde e [Boss Raid]
em negrito com faixa vermelha, preservando horario e texto completo.
O leitor pode ser minimizado; mantenha o jogo sem minimizar.
No modo VM / tela, nao cubra o jogo com outras janelas. Mantenha a sessao grafica
ativa e desbloqueada; RDP desconectado ou VM sem desktop ativo pode impedir captura.
Se o Windows recusar a captura, o leitor mostra Captura pausada e tenta novamente
a cada 3 segundos. Nao e possivel detectar alertas enquanto nao houver imagem.
Compativel com Windows 10/11 x64. VMs precisam executar o jogo e expor uma tela
capturavel; nao ha garantia para todo hipervisor ou driver grafico.

Mantenha a pasta _internal junto do executavel. Use uma pasta em que voce possa
gravar arquivos: logs e configuracoes sao salvos ao lado do executavel.
Internet e necessaria para Discord/WhatsApp. OCR e captura funcionam localmente.
Nenhum webhook, credencial, log pessoal ou captura de tela acompanha este ZIP.
Nao compartilhe discord.json ou whatsapp.json depois de configurar seus canais.

O codigo-fonte e os scripts para executar com Python estao em codigo-fonte.
''', encoding='utf-8')
source = app / 'codigo-fonte'
source.mkdir(exist_ok=True)
files = ('server_log_reader.py', 'server_log_worker.py', 'alert_tracker.py', 'screen_capture.py', 'tab_restore.py',
         'test_alerts.py', 'test_tab_restore.py', 'requirements.txt', 'Iniciar.bat', 'Instalar.bat',
         'README.md', 'discord.example.json', 'whatsapp.example.json',
         'Manter-sessao-VPS.ps1', 'Sair-do-RDP-manter-alertas.bat', 'VPS-24h.txt')
for name in files:
    shutil.copy2(root / name, source / name)
for name in ('discord.example.json', 'whatsapp.example.json', 'Manter-sessao-VPS.ps1',
             'Sair-do-RDP-manter-alertas.bat', 'VPS-24h.txt'):
    shutil.copy2(root / name, app / name)
archive = root / 'ExordionLogReader-portatil-v5.zip'
with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
    for path in sorted(app.rglob('*')):
        if path.is_file():
            assert path.name not in ('discord.json', 'whatsapp.json')
            assert 'logs' not in path.relative_to(app).parts
            bundle.write(path, path.relative_to(app.parent))
with zipfile.ZipFile(archive) as bundle:
    assert bundle.testzip() is None
print(f'{archive.name}: {archive.stat().st_size / 1024 / 1024:.1f} MB; integridade OK')
