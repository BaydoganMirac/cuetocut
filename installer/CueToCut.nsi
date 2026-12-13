Unicode true
Name "CueToCut"
OutFile "${SETUP_EXE}"
InstallDir "$LOCALAPPDATA\Programs\CueToCut"
RequestExecutionLevel user
SetCompressor /SOLID lzma
AllowSkipFiles off

!include "MUI2.nsh"
!include "WordFunc.nsh"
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
LangString InstallFileBlocked ${LANG_ENGLISH} "Setup cannot change a CueToCut file. Close CueToCut, check your access to the install folder, and try again."
LangString InstallFileBlocked ${LANG_TURKISH} "Kurulum bir CueToCut dosyasını değiştiremiyor. CueToCut'u kapat, kurulum klasörüne erişimi kontrol et ve tekrar dene."

!macro RequireWritableFile Path Problem
    ${If} ${FileExists} "${Path}"
        ClearErrors
        FileOpen $0 "${Path}" a
        ${If} ${Errors}
            MessageBox MB_OK|MB_ICONSTOP "${Problem}" /SD IDOK
            SetErrorLevel 32
            Abort
        ${EndIf}
        FileClose $0
    ${EndIf}
!macroend

!macro RemoveRetiredFile Name Digest
    !if ! /FileExists "${APP_BUNDLE}\_internal\${Name}"
        System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR\_internal\${Name}") i.r0'
        IntOp $0 $0 & 0x410 ; Directory, reparse point, or missing file.
        ${If} $0 == 0
            nsExec::ExecToStack /TIMEOUT=5000 '"$SYSDIR\certutil.exe" -hashfile "$INSTDIR\_internal\${Name}" SHA256'
            Pop $0
            Pop $1
            ${If} $0 == "0"
                ${WordFind} "$1" "$\r$\n" "+2" $1
                ${If} $1 == "${Digest}"
                    Delete "$INSTDIR\_internal\${Name}"
                ${EndIf}
            ${EndIf}
        ${EndIf}
    !endif
!macroend

!macro CheckRetiredDirectory Name
    System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR\_internal\${Name}") i.r0'
    IntOp $0 $0 & 0x410
    ${If} $0 != 16 ; Not a regular directory, or a junction.
        Return
    ${EndIf}
!macroend

Function RemoveRetiredEngine
    !include "retired-0.2.96.nsh"
FunctionEnd

Function RemoveRetiredRuntime
    ReadRegStr $0 HKCU "${UNINSTALL_KEY}" "InstallLocation"
    ${If} $0 != $INSTDIR
        Return
    ${EndIf}
    System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR") i.r0'
    System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR\_internal") i.r1'
    IntOp $0 $0 | $1
    IntOp $0 $0 & 0x400
    ${If} $0 != 0
        Return
    ${EndIf}

    ; The released 0.2.75 ZIP identifies these four retired runtime files by their contents.
    SetOutPath "$SYSDIR"
    !insertmacro RemoveRetiredFile "api-ms-win-crt-private-l1-1-0.dll" "1bc82bed6143d2bf1b6b08a7809f4a5e29317d6fddd338a7da3c0223522e4bbf"
    !insertmacro RemoveRetiredFile "libtommath.dll" "2d760fefb452665b6af8c8d9d29f3a8378f10fc0847cdd9938ea0cb5edf1d573"
    !insertmacro RemoveRetiredFile "tcl90.dll" "a1fb45f963b05cb083a97df1449c2023b484eb921d40a463da7501b0f60e0f70"
    !insertmacro RemoveRetiredFile "tcl9tk90.dll" "31f625c52e65d29d126e710ed8bab2ec964cb770e4fc59bc329dfff02cb6ddcf"
    Call RemoveRetiredEngine
    ClearErrors
    SetOutPath "$INSTDIR"
FunctionEnd

Function .onInit
    ${IfNot} ${RunningX64}
        MessageBox MB_OK|MB_ICONSTOP "$(NeedsX64)" /SD IDOK
        SetErrorLevel 1
        Abort
    ${EndIf}
FunctionEnd

Section "Install"
    !insertmacro RequireWritableFile "$INSTDIR\CueToCut.exe" "$(AppInUse)"
    !insertmacro RequireWritableFile "$INSTDIR\Uninstall.exe" "$(InstallFileBlocked)"
    !include "${INSTALL_PREFLIGHT}"
    SetShellVarContext current
    SetOutPath "$INSTDIR"
    File /r "${APP_BUNDLE}\*"
    ${IfNot} ${Errors}
        Call RemoveRetiredRuntime
    ${EndIf}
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
    !insertmacro RequireWritableFile "$INSTDIR\CueToCut.exe" "$(AppInUse)"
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
