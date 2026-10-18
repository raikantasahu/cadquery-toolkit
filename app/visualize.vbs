' Windows launcher without a console window: double-click to open
' the 3D viewer (visualize.py), or drop a file on it to open that file.
' Runs visualize.bat hidden (same conda lookup and env), logging its output to
' %TEMP%\visualize.log, and shows that log if it exits with an error. Use
' visualize.bat from cmd to see the output live.
Option Explicit
Dim shell, fso, here, logPath, cmd, arg, rc, log, text
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)
logPath = shell.ExpandEnvironmentStrings("%TEMP%") & "\visualize.log"

cmd = """" & here & "\visualize.bat"""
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
    MsgBox "visualize exited with code " & rc & "." & vbCrLf & "Log: " & logPath & _
           vbCrLf & vbCrLf & text, vbCritical, "visualize"
End If
