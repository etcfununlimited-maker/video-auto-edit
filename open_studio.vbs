Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
strDir = fso.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = strDir

Function IsServerUp()
    On Error Resume Next
    Set http = CreateObject("MSXML2.ServerXMLHTTP.6.0")
    http.setTimeouts 800, 800, 800, 800
    http.Open "GET", "http://127.0.0.1:8000/api/youtube-pack", False
    http.Send
    If Err.Number = 0 And http.Status >= 200 And http.Status < 500 Then
        IsServerUp = True
    Else
        IsServerUp = False
    End If
    On Error GoTo 0
End Function

If Not IsServerUp() Then
    strPy = "C:\Users\bhupp\AppData\Local\Programs\Python\Python312\pythonw.exe"
    If Not fso.FileExists(strPy) Then strPy = "pythonw.exe"
    WshShell.Run """" & strPy & """ -m uvicorn backend.main:app --host 127.0.0.1 --port 8000", 0, False
    For i = 1 To 30
        WScript.Sleep 500
        If IsServerUp() Then Exit For
    Next
End If

CreateObject("Shell.Application").ShellExecute "http://127.0.0.1:8000/", "", "", "open", 1
