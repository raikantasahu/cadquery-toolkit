' Windows launcher without a console window: double-click to open
' the Qt GUI (app_qt.py).
' Runs app_qt.bat hidden (same conda lookup and env), logging its output to
' its own %TEMP%\app_qt-*.log, so several GUIs can run at once. Deletes that
' log on success and shows it if the launch exits with an error. Use
' app_qt.bat from cmd to see the output live.
Option Explicit
Dim shell, fso, here, logPath, cmd, arg, rc, log, text
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)
' One log per launch: a shared log stays locked while a GUI runs, and a
' second launch would fail on that lock with code 1.
Do
    logPath = shell.ExpandEnvironmentStrings("%TEMP%") & "\app_qt-" & _
              fso.GetBaseName(fso.GetTempName()) & ".log"
Loop While fso.FileExists(logPath)

cmd = """" & here & "\app_qt.bat"""
For Each arg In WScript.Arguments
    cmd = cmd & " """ & arg & """"
Next
' stdin from nul so the .bat's "pause on failure" returns at once.
cmd = "cmd /c """ & cmd & " < nul > """ & logPath & """ 2>&1"""

rc = shell.Run(cmd, 0, True)
If rc <> 0 Then
    text = ""
    If fso.FileExists(logPath) Then
        Set log = fso.OpenTextFile(logPath, 1)
        If Not log.AtEndOfStream Then text = log.ReadAll
        log.Close
    End If
    If Len(text) > 3000 Then text = "..." & Right(text, 3000)
    MsgBox "app_qt exited with code " & rc & "." & vbCrLf & "Log: " & logPath & _
           vbCrLf & vbCrLf & text, vbCritical, "app_qt"
ElseIf fso.FileExists(logPath) Then
    fso.DeleteFile logPath
End If
