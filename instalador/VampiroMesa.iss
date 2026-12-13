; Instalador da Mesa de Vampiro: A Máscara (Inno Setup 6).
; Não compile à mão: use  py -3.12 instalador\compilar.py  (ele monta a pasta build\app a partir do git).

#ifndef AppVersao
  #define AppVersao "1.0"
#endif

[Setup]
SetupIconFile=..\ferramentas\icone.ico
AppId={{6E1B7F3A-58C2-4D0B-9C1E-7A6F0D2B9E41}
AppName=Vampiro: A Máscara - Mesa
AppVersion={#AppVersao}
AppPublisher=Mesa de Vampiro
DefaultDirName={localappdata}\VampiroMesa
DisableDirPage=no
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=saida
OutputBaseFilename=VampiroMesa-Instalador
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=Vampiro: A Máscara - Mesa
UsePreviousTasks=yes

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Messages]
pt.WelcomeLabel2=Isto vai instalar a Mesa de Vampiro: A Máscara no seu computador.%n%nO Narrador é o Claude Code: você vai precisar de uma conta do Claude (ou de uma chave da DeepSeek).%n%nO instalador também baixa o que faltar: Python 3.12, Git e Claude Code. Depois de instalada, a mesa se atualiza sozinha toda vez que você abrir.

[Tasks]
Name: "modelos"; Description: "Baixar agora os modelos de IA local (pode levar bastante tempo)"; GroupDescription: "Modelos de IA local — se preferir, baixe depois pela engrenagem (⚙) da mesa:"; Flags: unchecked
Name: "modelos\kokoro"; Description: "Voz do Narrador — Kokoro (~1 GB, roda em qualquer PC)"
Name: "modelos\whisper"; Description: "Microfone — Whisper (~1 a 3 GB, fale em vez de digitar)"
Name: "modelos\chatterbox"; Description: "Voz natural — Chatterbox (~6 GB, só com placa de vídeo NVIDIA)"; Flags: unchecked
Name: "desktopicon"; Description: "Criar atalho na Área de Trabalho"; GroupDescription: "Atalhos:"

[Files]
Source: "build\app\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
; O livro (opcional) vem do PC do jogador, escolhido na página "Livro de regras".
Source: "{code:LivroPdf}"; DestDir: "{app}\regras"; DestName: "livro.pdf"; Flags: external skipifsourcedoesntexist ignoreversion; Check: TemArquivo(0)
Source: "{code:LivroTxt}"; DestDir: "{app}\regras"; DestName: "livro.txt"; Flags: external skipifsourcedoesntexist ignoreversion; Check: TemArquivo(1)

[Icons]
Name: "{userprograms}\Vampiro - A Máscara"; Filename: "{app}\Iniciar.bat"; WorkingDir: "{app}"; IconFilename: "{app}\ferramentas\icone.ico"
Name: "{userprograms}\Vampiro - Entrar no Claude"; Filename: "{app}\Entrar no Claude.bat"; WorkingDir: "{app}"
Name: "{userprograms}\Vampiro - Pasta da mesa"; Filename: "{app}"
Name: "{userprograms}\Desinstalar Vampiro - Mesa"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Vampiro - A Máscara"; Filename: "{app}\Iniciar.bat"; WorkingDir: "{app}"; IconFilename: "{app}\ferramentas\icone.ico"; Tasks: desktopicon

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\instalador\instalar.ps1"" -Modelos ""{code:ModelosEscolhidos}"""; WorkingDir: "{app}"; StatusMsg: "Configurando a mesa (Python, Git, Claude Code, pacotes)... acompanhe na janela azul."; Flags: waituntilterminated
Filename: "{app}\Entrar no Claude.bat"; WorkingDir: "{app}"; Description: "Entrar na conta do Claude agora (necessário na primeira vez)"; Flags: postinstall shellexec nowait skipifsilent
Filename: "{app}\Iniciar.bat"; WorkingDir: "{app}"; Description: "Abrir a mesa"; Flags: postinstall shellexec nowait skipifsilent unchecked

[UninstallDelete]
Type: filesandordirs; Name: "{app}\ferramentas\.venv-chatterbox"
Type: filesandordirs; Name: "{app}\ferramentas\__pycache__"
Type: filesandordirs; Name: "{app}\.instalacao"

[Code]
var
  PaginaLivro: TInputFileWizardPage;

procedure InitializeWizard;
begin
  PaginaLivro := CreateInputFilePage(wpSelectTasks,
    'Livro de regras (opcional)',
    'O Narrador consulta o livro do Vampiro: A Máscara 3ª edição para aplicar as regras.',
    'O livro não vem junto com a mesa (tem direitos autorais). Se você tem o PDF, indique abaixo. '
    + 'Se também tiver o livro.txt (o texto já corrigido, com as páginas marcadas), indique também: '
    + 'fica bem melhor que o texto tirado do PDF. Pode deixar em branco e copiar depois para a pasta "regras" da mesa.');
  PaginaLivro.Add('Livro em PDF (livro.pdf):', 'PDF (*.pdf)|*.pdf|Todos os arquivos|*.*', '.pdf');
  PaginaLivro.Add('Texto do livro (livro.txt), se tiver:', 'Texto (*.txt)|*.txt|Todos os arquivos|*.*', '.txt');
end;

function LivroPdf(Param: String): String;
begin
  Result := PaginaLivro.Values[0];
end;

function LivroTxt(Param: String): String;
begin
  Result := PaginaLivro.Values[1];
end;

function TemArquivo(Indice: Integer): Boolean;
begin
  Result := (Trim(PaginaLivro.Values[Indice]) <> '') and FileExists(PaginaLivro.Values[Indice]);
end;

function ModelosEscolhidos(Param: String): String;
begin
  Result := '';
  if WizardIsTaskSelected('modelos\kokoro') then Result := Result + 'kokoro,';
  if WizardIsTaskSelected('modelos\whisper') then Result := Result + 'whisper,';
  if WizardIsTaskSelected('modelos\chatterbox') then Result := Result + 'chatterbox,';
end;
