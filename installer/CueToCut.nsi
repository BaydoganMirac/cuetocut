Unicode true
Name "CueToCut"
OutFile "${SETUP_EXE}"
InstallDir "$LOCALAPPDATA\Programs\CueToCut"
RequestExecutionLevel user
SetCompressor /SOLID lzma

!include "MUI2.nsh"
!include "x64.nsh"
!define MUI_ICON "${APP_ICON}"
!define MUI_UNICON "${APP_ICON}"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\CueToCut.exe"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\CueToCut"
!define STARTUP_KEY "Software\Microsoft\Windows\CurrentVersion\Run"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "Turkish"

VIProductVersion "${APP_VERSION}.0"
VIAddVersionKey /LANG=1033 "ProductName" "CueToCut"
VIAddVersionKey /LANG=1033 "CompanyName" "CueToCut"
VIAddVersionKey /LANG=1033 "FileDescription" "CueToCut Windows Setup"
VIAddVersionKey /LANG=1033 "FileVersion" "${APP_VERSION}.0"
VIAddVersionKey /LANG=1033 "LegalCopyright" "CueToCut"

LangString NeedsX64 ${LANG_ENGLISH} "CueToCut needs 64-bit Windows."
LangString NeedsX64 ${LANG_TURKISH} "CueToCut için 64 bit Windows gerekir."
LangString AppInUse ${LANG_ENGLISH} "CueToCut is in use. Let any work finish, close CueToCut, then try again."
LangString AppInUse ${LANG_TURKISH} "CueToCut kullanımda. Çalışan işin bitmesini bekle, CueToCut'u kapat ve tekrar dene."

!macro RequireApplicationClosed
    ${If} ${FileExists} "$INSTDIR\CueToCut.exe"
        ClearErrors
        FileOpen $0 "$INSTDIR\CueToCut.exe" a
        ${If} ${Errors}
            MessageBox MB_OK|MB_ICONSTOP "$(AppInUse)" /SD IDOK
            SetErrorLevel 32
            Abort
        ${EndIf}
        FileClose $0
    ${EndIf}
!macroend

Function .onInit
    ${IfNot} ${RunningX64}
        MessageBox MB_OK|MB_ICONSTOP "$(NeedsX64)" /SD IDOK
        SetErrorLevel 1
        Abort
    ${EndIf}
FunctionEnd

Section "Install"
    !insertmacro RequireApplicationClosed
    SetShellVarContext current
    SetOutPath "$INSTDIR"
    File /r "${APP_BUNDLE}\*"
    CreateShortcut "$SMPROGRAMS\CueToCut.lnk" "$INSTDIR\CueToCut.exe"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "CueToCut"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\CueToCut.exe"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${APP_VERSION}"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "CueToCut"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
    !insertmacro RequireApplicationClosed
    SetShellVarContext current
    ReadRegStr $0 HKCU "${STARTUP_KEY}" "CueToCut"
    ${If} $0 == '"$INSTDIR\CueToCut.exe" --sign-in'
        DeleteRegValue HKCU "${STARTUP_KEY}" "CueToCut"
    ${EndIf}
    !include "${UNINSTALL_FILES}"
    Delete "$INSTDIR\Uninstall.exe"
    Delete "$SMPROGRAMS\CueToCut.lnk"
    DeleteRegKey HKCU "${UNINSTALL_KEY}"
    RMDir "$INSTDIR"
SectionEnd
