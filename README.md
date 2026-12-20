# Leitor do Server Log do Exordion

Aplicativo local para acompanhar a aba **Server Log** em uma janela Exordion. Ele captura a janela com Windows Graphics Capture, usa OCR local para reconhecer as linhas e grava as mensagens em `logs/`. Se detectar “Boss Raid” ou “Elite Raid”, pode enviar um aviso de WhatsApp usando a API da Twilio. As capturas e o texto do jogo ficam neste computador.

## Como usar

O recorte inicial cobre apenas a parte inferior do Server Log, conforme a captura de referência. A primeira leitura serve como referência: mensagens que já estavam visíveis não são gravadas. Depois, o programa grava cada linha nova apenas quando ela aparece.

1. Execute `Instalar.bat` uma vez. Ele instala as dependências Python e os modelos OCR necessários.
2. No Exordion, abra a aba **Server Log** e deixe a janela do jogo aberta.
3. Execute `Iniciar.bat` e selecione a janela/personagem correto.
4. Clique em **Selecionar área…** e arraste diretamente no monitor sobre as linhas do Server Log. Solte o botão para confirmar; `Esc` cancela.
5. Na janela principal, clique em **Iniciar leitura**. O programa acompanha somente o retângulo escolhido.
6. Minimize o leitor para deixá-lo trabalhando em segundo plano. As mensagens ficam no painel e são gravadas em `logs/`.
7. Clique em **Parar** para encerrar a captura.

### Restaurar a aba após reconnect

A opção **Restaurar Server Log** vem marcada. O leitor procura as abas logo acima da área selecionada e confirma em duas leituras que **Default** está com texto branco e **Server Log** não está selecionado. Então envia um clique somente à aba Server Log da janela escolhida. Ele não move o cursor nem troca o foco para outro programa.

Enquanto Default estiver selecionado ou a troca estiver aguardando confirmação, o texto desse canal não gera mensagens nem alertas. O leitor confirma que o Server Log ficou branco antes de retomar. As tentativas de clique têm intervalo mínimo de 15 segundos. Mensagens de acompanhamento aparecem no painel.

Mantenha as duas abas visíveis e o jogo sem outra janela cobrindo a aba Server Log. Se as abas não forem reconhecidas, selecione Server Log manualmente. Para usar Default sem retorno automático, desmarque a opção antes de iniciar a leitura. Se o jogo estiver executando como administrador, o leitor pode precisar das mesmas permissões para que o clique seja aceito.

## Avisos por WhatsApp

O botão **Alertas…** permite configurar Discord e WhatsApp, habilitar cada canal e **Salvar e enviar teste**. As mensagens novas que contêm **Boss Raid**, **Elite Raid** ou **transferred** disparam os canais habilitados, sem distinguir maiúsculas e minúsculas. O Discord recebe todo o texto reconhecido da mensagem, com apenas o nome do servidor extraído dos parênteses do título da janela, por exemplo **Celesta**. O personagem e a versão do cliente não são enviados. Os alertas aparecem em um bloco com **[Elite Raid]** em negrito e faixa lateral verde, ou **[Boss Raid]** em negrito e faixa lateral vermelha. O horário e o restante da mensagem são preservados. Textos acima de 4096 caracteres formatados são divididos em vários blocos. O texto já visível ao iniciar serve apenas como referência e não dispara alertas.

Para Discord, abra as configurações de um canal de texto no seu servidor, vá a **Integrações → Webhooks**, crie um webhook e copie sua URL para a aba Discord do leitor. Habilite o canal e salve. O arquivo `discord.json` fica neste computador e é ignorado pelo Git. Não compartilhe a URL do webhook: ela permite enviar mensagens ao canal. O envio usa confirmação do Discord e bloqueia menções vindas do texto reconhecido ([documentação Discord](https://github.com/discord/discord-api-docs/blob/main/developers/resources/webhook.mdx)). Ative as notificações desse canal no Discord do celular para receber avisos; a entrega da notificação depende das suas configurações do aplicativo.

Cada leitura dispara apenas a mensagem de alerta mais recente, usando o horário do Server Log quando disponível. Durante a captura, o leitor lembra mensagens já vistas para evitar reenviar linhas antigas que o OCR reconheça novamente. Linhas de continuação são incluídas na mensagem correspondente.

O envio usa a API do WhatsApp pela Twilio. É preciso ter uma conta Twilio configurada para WhatsApp, com número remetente habilitado e destinatário que autorizou receber os avisos. Copie `whatsapp.example.json` para `whatsapp.json` e preencha SID, token, remetente `whatsapp:+...` e destinatário `whatsapp:+...`. Para alertas fora da janela de atendimento de 24 horas, também configure `content_sid` com um template WhatsApp aprovado que tenha a variável `{{1}}`; o leitor insere o texto do raid nessa variável. Sem `content_sid`, o programa tenta enviar como texto de sessão, que só funciona dentro da janela de atendimento. O arquivo real é ignorado pelo Git. Não compartilhe o token no chat. Sem esse arquivo, o leitor continua funcionando e mostra que a configuração está faltando. ([regras de envio Twilio](https://www.twilio.com/docs/whatsapp/key-concepts?display=embedded))

Há várias janelas Exordion? Escolha a que corresponde ao personagem em que o Server Log está aberto. Não minimize o jogo; o leitor precisa que a janela continue aberta para a captura.

## Requisitos

A versão portátil inclui Python, bibliotecas e modelos OCR para Windows 10/11 x64. Extraia toda a pasta e execute `Iniciar.bat`.

Em máquinas virtuais ou sistemas sem Windows Graphics Capture funcional, marque **Modo VM / tela** antes de iniciar. Esse modo captura a área visível da janela pelo desktop e não depende da API que controla a borda de captura. No modo automático, o leitor também tenta esse método se a captura gráfica falhar ou não entregar a primeira imagem em oito segundos.

O modo de tela exige jogo visível, sem outras janelas cobrindo o Server Log, e sessão gráfica ativa e desbloqueada. Desconectar RDP, bloquear o Windows ou desativar a tela virtual pode impedir a captura. O funcionamento em uma VM depende do desktop e driver expostos pelo hipervisor; precisa ser conferido no ambiente de destino.

Se ocorrer `screen grab failed`, o leitor pausa a captura e tenta novamente a cada três segundos. A leitura retoma quando o Windows volta a fornecer imagens; durante a pausa não há detecção de alertas.

Windows 10/11 e Python 3.9 ou superior. `Instalar.bat` instala RapidOCR, ONNX Runtime, OpenCV e captura de janela. A primeira execução pode baixar modelos OCR. As mensagens do jogo só são transmitidas quando um alerta de raid é detectado e o WhatsApp estiver configurado.
