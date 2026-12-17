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
Name: "modelos"; Description: "Baixar, configurar e testar agora os modelos de IA local (pode levar bastante tempo)"; GroupDescription: "{code:TextoModelos}"
Name: "modelos\whisper"; Description: "Microfone — Whisper ({code:TextoWhisper})"
Name: "modelos\imagens"; Description: "Imagens offline — FLUX.2 klein (baixa ~16 GB, ocupa ~6 GB depois; {code:TextoPlaca})"; Check: PlacaBoa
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
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\instalador\instalar.ps1"" -Modelos ""{code:ModelosEscolhidos}"""; WorkingDir: "{app}"; StatusMsg: "Configurando a mesa (Python, Git, Claude Code, pacotes e os modelos de IA escolhidos)... acompanhe na janela azul."; Flags: waituntilterminated
Filename: "{app}\Entrar no Claude.bat"; WorkingDir: "{app}"; Description: "Entrar na conta do Claude agora (necessário na primeira vez)"; Flags: postinstall shellexec nowait skipifsilent
Filename: "{app}\Iniciar.bat"; WorkingDir: "{app}"; Description: "Abrir a mesa"; Flags: postinstall shellexec nowait skipifsilent unchecked

[UninstallDelete]
Type: filesandordirs; Name: "{app}\ferramentas\.venv-chatterbox"
Type: filesandordirs; Name: "{app}\ferramentas\__pycache__"
Type: filesandordirs; Name: "{app}\.instalacao"

[Code]
var
  PaginaLivro: TInputFileWizardPage;
  PlacaNome, PlacaMotivo: String;
  PlacaVramMB, PlacaDriver: Integer;

{ Pergunta ao driver da NVIDIA qual é a placa (nome, memória, versão do driver). }
procedure DetectarPlaca;
var
  Exe, Linha, Resto: String;
  Saida: TExecOutput;
  Codigo, I, P: Integer;
begin
  PlacaNome := '';
  PlacaVramMB := 0;
  PlacaDriver := 0;
  if IsWin64 then Exe := ExpandConstant('{sysnative}\nvidia-smi.exe') else Exe := ExpandConstant('{sys}\nvidia-smi.exe');
  if FileExists(Exe) then
    try
      if ExecAndCaptureOutput(Exe, '--query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits', '',
                              SW_HIDE, ewWaitUntilTerminated, Codigo, Saida) and (Codigo = 0) then
        for I := 0 to GetArrayLength(Saida.StdOut) - 1 do
        begin
          Linha := Trim(Saida.StdOut[I]);
          P := Pos(',', Linha);
          if P = 0 then Continue;
          Resto := Trim(Copy(Linha, P + 1, Length(Linha)));
          if StrToIntDef(Trim(Copy(Resto, 1, Pos(',', Resto) - 1)), 0) > PlacaVramMB then
          begin
            PlacaNome := Trim(Copy(Linha, 1, P - 1));
            PlacaVramMB := StrToIntDef(Trim(Copy(Resto, 1, Pos(',', Resto) - 1)), 0);
            Resto := Trim(Copy(Resto, Pos(',', Resto) + 1, Length(Resto)));
            if Pos('.', Resto) > 0 then Resto := Copy(Resto, 1, Pos('.', Resto) - 1);
            PlacaDriver := StrToIntDef(Resto, 0);
          end;
        end;
    except
    end;
  if PlacaNome = '' then
    PlacaMotivo := 'este PC não tem placa NVIDIA'
  else if PlacaVramMB < 7600 then
    PlacaMotivo := 'a placa ' + PlacaNome + ' tem ' + IntToStr(Round(PlacaVramMB / 1024.0)) + ' GB (precisa de 8 GB)'
  else if (PlacaDriver > 0) and (PlacaDriver < 570) then
    PlacaMotivo := 'o driver da NVIDIA é antigo (' + IntToStr(PlacaDriver) + '); atualize em nvidia.com/drivers e rode o instalador de novo'
  else
    PlacaMotivo := '';
end;

function InitializeSetup: Boolean;
begin
  DetectarPlaca;
  Result := True;
end;

function PlacaBoa: Boolean;
begin
  Result := PlacaMotivo = '';
end;

function TextoPlaca(Param: String): String;
begin
  Result := 'placa ' + PlacaNome + ', ' + IntToStr(Round(PlacaVramMB / 1024.0)) + ' GB';
end;

function TextoWhisper(Param: String): String;
begin
  if (PlacaNome <> '') and ((PlacaDriver = 0) or (PlacaDriver >= 570)) then
    Result := '~3 GB, roda na placa de vídeo; fale em vez de digitar'
  else
    Result := '~1 GB, roda no processador; fale em vez de digitar';
end;

function TextoModelos(Param: String): String;
begin
  Result := 'Modelos de IA local (rodam neste PC, de graça; também dá para baixar depois pela engrenagem ⚙ da mesa):';
  if not PlacaBoa then
    Result := Result + '  [imagens offline indisponíveis: ' + PlacaMotivo + ']';
end;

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
  if WizardIsTaskSelected('modelos\whisper') then Result := Result + 'whisper,';
  if WizardIsTaskSelected('modelos\imagens') then Result := Result + 'imagens,';
end;
