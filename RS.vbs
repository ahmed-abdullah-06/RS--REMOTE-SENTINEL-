' ============================================================
'  R.S. - Red Shirt AI Agent
'  RS.vbs — Windows entry point (double-click to start RS)
'
'  Starts RS silently in the background — no terminal window.
'  Just a red tray icon + the hacker-OS GUI.
' ============================================================

Option Explicit

Dim shell, fso, scriptDir, pythonw, pythonExe, launchPath

Set shell = CreateObject("WScript.Shell")
Set fso   = CreateObject("Scripting.FileSystemObject")

' Folder this .vbs lives in (= the RS project folder)
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)

' Try pythonw.exe first (no console window), fall back to python.exe
pythonw = shell.ExpandEnvironmentStrings("%LOCALAPPDATA%") & _
          "\Programs\Python\Python313\pythonw.exe"

If Not fso.FileExists(pythonw) Then
    ' Check the registry for the real Python install path
    On Error Resume Next
    Dim regPath
    regPath = shell.RegRead( _
        "HKCU\Software\Python\PythonCore\3.13\InstallPath\")
    If Err.Number = 0 Then
        If fso.FileExists(regPath & "pythonw.exe") Then
            pythonw = regPath & "pythonw.exe"
        End If
    End If
    On Error GoTo 0
End If

If fso.FileExists(pythonw) Then
    pythonExe = pythonw
Else
    ' Last resort — plain python (may flash a console briefly)
    pythonExe = "python.exe"
End If

launchPath = scriptDir & "\launch.py"

If fso.FileExists(launchPath) Then
    shell.Run """" & pythonExe & """ """ & launchPath & """", 0, False
Else
    MsgBox "RS launcher not found:" & vbCrLf & launchPath, _
           vbCritical, "RS — Red Shirt AI Agent"
End If

Set shell = Nothing
Set fso   = Nothing
