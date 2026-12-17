Set objFSO = CreateObject("Scripting.FileSystemObject")
Set objShell = CreateObject("WScript.Shell")
strDir = objFSO.GetParentFolderName(WScript.ScriptFullName)

strPortablePy = strDir & "\python\pythonw.exe"
strVenvPy = strDir & "\xiaozhi-server\.venv\Scripts\pythonw.exe"

If objFSO.FileExists(strPortablePy) Then
    strPy = strPortablePy
ElseIf objFSO.FileExists(strVenvPy) Then
    strPy = strVenvPy
Else
    MsgBox "No se encontró el entorno de Python. Ejecuta primero 1_INSTALAR_Y_CONFIGURAR.bat.", 16, "Volt Cyberpunk"
    WScript.Quit 1
End If

strCmd = """" & strPy & """ """ & strDir & "\volt_desktop.py"""
objShell.Run strCmd, 0, False
