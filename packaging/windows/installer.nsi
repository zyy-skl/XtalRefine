Unicode true
RequestExecutionLevel user
ManifestDPIAware true
SetCompressor /SOLID lzma
SetCompressorDictSize 16
CRCCheck force
!include "MUI2.nsh"
!include "x64.nsh"
!include "nsDialogs.nsh"
!include "LogicLib.nsh"
!define PRODUCT "XtalRefine Portable 3.1"
!define BUILDID "0.14.0-beta.1+portable.3.1"
!define REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\XtalRefinePortable31"
Name "${PRODUCT} (Windows x64)"
OutFile "XtalRefine-Portable-3.1-Setup-x64.exe"
InstallDir "$LOCALAPPDATA\Programs\${PRODUCT}"
BrandingText "XtalRefine Portable 3.1   |   Windows x64"
VIProductVersion "3.1.0.0"
VIAddVersionKey "ProductName" "${PRODUCT}"
VIAddVersionKey "ProductVersion" "3.1"
VIAddVersionKey "FileDescription" "XtalRefine offline installer for Windows x64"
VIAddVersionKey "FileVersion" "3.1.0.0"
VIAddVersionKey "LegalCopyright" "XtalRefine contributors, MIT"
ShowInstDetails show
ShowUninstDetails show
Var Cpu
Var Gpu
Var Mode
Var ProbeCode
Var Status
Var CheckText

!define MUI_ABORTWARNING
Page custom HardwarePage
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
Page custom SummaryPage
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "SimpChinese"

LangString WrongArch ${LANG_ENGLISH} "This package requires x64 Windows."
LangString WrongArch ${LANG_SIMPCHINESE} "此安装包仅适用于 x64 Windows。"
LangString Heading ${LANG_ENGLISH} "Hardware and version"
LangString Heading ${LANG_SIMPCHINESE} "硬件检测与安装版本"
LangString Desc ${LANG_ENGLISH} "One offline package includes CPU FP64, GPU FP64 and Ozaki-7."
LangString Desc ${LANG_SIMPCHINESE} "同一离线包内含 CPU FP64、原生 GPU FP64 和 Ozaki-7。"
LangString Ozaki ${LANG_ENGLISH} "Expected default mode: GPU Ozaki-7. The driver and runtime will be checked after setup."
LangString Ozaki ${LANG_SIMPCHINESE} "预计默认使用 GPU Ozaki-7。安装后将检查驱动和运行环境。"
LangString Native ${LANG_ENGLISH} "Expected default mode: native GPU FP64. Requires CUDA 12 cuBLAS and cuBLASLt. Neither library is bundled."
LangString Native ${LANG_SIMPCHINESE} "预计默认使用原生 GPU FP64。需要 CUDA 12 的 cuBLAS 和 cuBLASLt，本包未附带这两个库。"
LangString CpuOnly ${LANG_ENGLISH} "No compatible GPU was visible to CUDA. Auto mode will use CPU FP64."
LangString CpuOnly ${LANG_SIMPCHINESE} "CUDA 没有检测到可用的兼容显卡。自动模式将使用 CPU FP64。"
LangString NoProbe ${LANG_ENGLISH} "Unable to predict GPU mode. CPU FP64 is included. Check the driver with --doctor."
LangString NoProbe ${LANG_SIMPCHINESE} "暂时无法判断 GPU 模式。安装包包含 CPU FP64，可运行 --doctor 检查驱动。"
LangString Done ${LANG_ENGLISH} "Installation complete"
LangString Done ${LANG_SIMPCHINESE} "安装完成"
LangString Good ${LANG_ENGLISH} "Backend initialized. Run XtalRefine.exe --doctor for an arithmetic check."
LangString Good ${LANG_SIMPCHINESE} "计算后端初始化成功。可用 XtalRefine.exe --doctor 进行数值自检。"
LangString Warn ${LANG_ENGLISH} "GPU initialization failed. Use --backend cpu. For native FP64 check CUDA 12 cuBLAS and cuBLASLt or run --install-cublas after reviewing the NVIDIA terms."
LangString Warn ${LANG_SIMPCHINESE} "GPU 初始化失败。可用 --backend cpu。原生 FP64 需检查 CUDA 12 的 cuBLAS 和 cuBLASLt，也可在阅读 NVIDIA 条款后运行 --install-cublas。"
LangString Used ${LANG_ENGLISH} "This version is already registered or the destination is in use. Uninstall the existing version first or select a new folder."
LangString Used ${LANG_SIMPCHINESE} "此版本已安装或目标目录已存在。请先卸载已有版本，或选择一个新目录。"
LangString Broken ${LANG_ENGLISH} "The installed files failed verification. Check the installation details."
LangString Broken ${LANG_SIMPCHINESE} "安装文件校验失败，请查看安装详情。"
LangString PathHint ${LANG_ENGLISH} "Start menu: XtalRefine Portable 3.1 > XtalRefine CLI"
LangString PathHint ${LANG_SIMPCHINESE} "开始菜单入口为 XtalRefine Portable 3.1 下的 XtalRefine CLI。"

Function .onInit
  SetShellVarContext current
  SetRegView 64
  ${IfNot} ${IsNativeAMD64}
    MessageBox MB_ICONSTOP|MB_OK "$(WrongArch)" /SD IDOK
    SetErrorLevel 2
    Abort
  ${EndIf}
  ReadRegStr $Cpu HKLM "HARDWARE\DESCRIPTION\System\CentralProcessor\0" "ProcessorNameString"
  InitPluginsDir
  File /oname=$PLUGINSDIR\XtrProbe.exe "payload\XtrProbe.exe"
  nsExec::ExecToStack /TIMEOUT=20000 '"$PLUGINSDIR\XtrProbe.exe"'
  Pop $ProbeCode
  Pop $Gpu
  StrCpy $Mode "$(NoProbe)"
  ${If} $ProbeCode == "0"
    StrCpy $Mode "$(Ozaki)"
  ${ElseIf} $ProbeCode == "10"
    StrCpy $Mode "$(Native)"
  ${ElseIf} $ProbeCode == "20"
    StrCpy $Mode "$(CpuOnly)"
  ${EndIf}
FunctionEnd

Function HardwarePage
  !insertmacro MUI_HEADER_TEXT "$(Heading)" "$(Desc)"
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateLabel} 0 0 100% 14u "${PRODUCT}    |    Windows x64    |    .NET 8.0.34"
  Pop $0
  SetCtlColors $0 155788 transparent
  ${NSD_CreateLabel} 0 17u 100% 14u "CPU   $Cpu"
  Pop $0
  nsDialogs::CreateControl EDIT "${DEFAULT_STYLES}|${ES_MULTILINE}|${ES_READONLY}|${WS_VSCROLL}|${ES_AUTOVSCROLL}" "${WS_EX_CLIENTEDGE}" 0 34u 100% 67u "$Gpu"
  Pop $0
  ${NSD_CreateLabel} 0 107u 100% 32u "$Mode"
  Pop $0
  ${NSD_CreateLabel} 0 134u 100% 12u "CLI   ${BUILDID}"
  Pop $0
  nsDialogs::Show
FunctionEnd

Function SummaryPage
  !insertmacro MUI_HEADER_TEXT "$(Done)" "$(PathHint)"
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateLabel} 0 0 100% 14u "${PRODUCT}    |    Windows x64    |    ${BUILDID}"
  Pop $0
  SetCtlColors $0 155788 transparent
  ${NSD_CreateLabel} 0 17u 100% 22u "$INSTDIR\XtalRefine.exe"
  Pop $0
  nsDialogs::CreateControl EDIT "${DEFAULT_STYLES}|${ES_MULTILINE}|${ES_READONLY}|${WS_VSCROLL}|${ES_AUTOVSCROLL}" "${WS_EX_CLIENTEDGE}" 0 41u 100% 65u "$CheckText"
  Pop $0
  ${NSD_CreateLabel} 0 110u 100% 36u "$Status"
  Pop $0
  nsDialogs::Show
FunctionEnd

Section "Portable CLI"
  ReadRegStr $0 HKCU "${REGKEY}" "InstallLocation"
  StrLen $1 $INSTDIR
  ${If} $0 != ""
  ${OrIf} $1 > 150
  ${OrIf} ${FileExists} "$INSTDIR"
  ${OrIf} ${FileExists} "$INSTDIR\*.*"
  ${OrIf} ${FileExists} "$SMPROGRAMS\${PRODUCT}\*.*"
    MessageBox MB_ICONSTOP|MB_OK "$(Used)" /SD IDOK
    SetErrorLevel 2
    Abort
  ${EndIf}
  DetailPrint "${PRODUCT} | Windows x64 | ${BUILDID}"
  DetailPrint "CPU   $Cpu"
  DetailPrint "$Gpu"
  DetailPrint "$Mode"
  SetOutPath "$INSTDIR"
  SetOverwrite off
  File /r "payload\*"
  nsExec::ExecToStack /TIMEOUT=60000 '"$INSTDIR\XtalRefine.exe" --verify-package'
  Pop $0
  Pop $1
  DetailPrint "$1"
  ${If} $0 != "0"
    SetOutPath "$TEMP"
    !include "remove.nsh"
    RMDir "$INSTDIR"
    MessageBox MB_ICONSTOP|MB_OK "$(Broken)" /SD IDOK
    SetErrorLevel 2
    Abort
  ${EndIf}
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${REGKEY}" "DisplayName" "${PRODUCT} (Windows x64)"
  WriteRegStr HKCU "${REGKEY}" "DisplayVersion" "3.1"
  WriteRegStr HKCU "${REGKEY}" "Publisher" "XtalRefine Portable contributors"
  WriteRegStr HKCU "${REGKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${REGKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${REGKEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${REGKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${REGKEY}" "NoRepair" 1
  CreateDirectory "$SMPROGRAMS\${PRODUCT}"
  CreateShortCut "$SMPROGRAMS\${PRODUCT}\XtalRefine CLI.lnk" "$SYSDIR\cmd.exe" '/D /K ".\XtalRefine.exe --help"' "$INSTDIR\XtalRefine.exe"
  CreateShortCut "$SMPROGRAMS\${PRODUCT}\Uninstall.lnk" "$INSTDIR\Uninstall.exe"
  nsExec::ExecToStack /TIMEOUT=45000 '"$INSTDIR\XtalRefine.exe" --device-info'
  Pop $0
  Pop $CheckText
  DetailPrint "$CheckText"
  StrCpy $Status "$(Good)"
  ${If} $0 != "0"
    StrCpy $Status "$(Warn)"
  ${EndIf}
  DetailPrint "$Status"
  SetErrorLevel 0
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  SetRegView 64
  ReadRegStr $0 HKCU "${REGKEY}" "InstallLocation"
  ${If} $0 != $INSTDIR
    SetErrorLevel 2
    Abort
  ${EndIf}
  SetOutPath "$TEMP"
  !include "remove.nsh"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\${PRODUCT}\XtalRefine CLI.lnk"
  Delete "$SMPROGRAMS\${PRODUCT}\Uninstall.lnk"
  RMDir "$SMPROGRAMS\${PRODUCT}"
  DeleteRegKey HKCU "${REGKEY}"
SectionEnd
