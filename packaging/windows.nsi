Unicode True
!include "MUI2.nsh"
!include "x64.nsh"
Name "ClipMind preview"
OutFile "ClipMind-Windows-x64-Setup.exe"
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\Programs\ClipMind"
SetCompressor /SOLID lzma
!define MUI_WELCOMEPAGE_TEXT "Install ClipMind for this Windows account. Setup downloads Python 3.12 and the locked dependencies. Speech model weights download on first transcription. Close ClipMind before installing."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "source\LICENSE"
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_OK "This build requires 64-bit Windows."
    Abort
  ${EndIf}
FunctionEnd

Section "ClipMind"
  SetOutPath "$INSTDIR"
  File "uv.exe"
  File "LICENSE-APACHE"
  File "LICENSE-MIT"
  SetOutPath "$INSTDIR\source"
  File /r "source\*"
  DetailPrint "Downloading the managed Python runtime and installing ClipMind"
  ; Keep the environment inside the installer-owned directory.
  System::Call 'Kernel32::SetEnvironmentVariable(t "UV_PROJECT_ENVIRONMENT", t "$INSTDIR\env") i.r1'
  ClearErrors
  ExecWait '"$INSTDIR\uv.exe" sync --frozen --python 3.12 --managed-python --no-dev --no-editable' $0
  IfErrors failed
  IntCmp $0 0 installed failed failed
  failed:
    MessageBox MB_ICONSTOP "Setup could not install ClipMind. Check the network and available disk space, then run setup again."
    SetErrorLevel 1
    Abort
  installed:
  SetOutPath "$INSTDIR\env\Scripts"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\ClipMind.lnk" "$INSTDIR\env\Scripts\clipmind-app.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ClipMind" "DisplayName" "ClipMind preview"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ClipMind" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  MessageBox MB_YESNO|MB_DEFBUTTON2 "Use Windows Package Manager to install FFmpeg and Tesseract? You can skip this if both are already installed. These shared tools stay installed when you remove ClipMind." /SD IDNO IDNO skip
  ClearErrors
  ExecWait '"$LOCALAPPDATA\Microsoft\WindowsApps\winget.exe" install -e --id Gyan.FFmpeg --source winget' $0
  IfErrors missing
  ExecWait '"$LOCALAPPDATA\Microsoft\WindowsApps\winget.exe" install -e --id UB-Mannheim.TesseractOCR --source winget' $1
  IfErrors missing
  IntCmp $0 0 second missing missing
  second:
  IntCmp $1 0 skip missing missing
  missing:
    MessageBox MB_OK "Check FFmpeg and Tesseract under Settings after opening ClipMind. Install missing tools before extracting."
  skip:
SectionEnd

Section "Uninstall"
  Delete "$SMPROGRAMS\ClipMind.lnk"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ClipMind"
  Delete "$INSTDIR\uv.exe"
  Delete "$INSTDIR\LICENSE-APACHE"
  Delete "$INSTDIR\LICENSE-MIT"
  RMDir /r "$INSTDIR\source"
  RMDir /r "$INSTDIR\env"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
