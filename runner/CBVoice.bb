; Optional recording metadata for the dialogue assets in the local allowlist.
Type CBVoiceAsset
    Field path$
End Type
Global CBVoiceRead%

Function CBVoiceStart(path$,channel%)
    If channel=0 Or channel=-1 Or (Not CBIOStarted) Then Return
    If Not CBVoiceRead Then
        CBVoiceRead=True
        Local source%=ReadFile("CB-voice-list.txt")
        If source=0 Then Return
        While Not Eof(source)
            Local asset.CBVoiceAsset=New CBVoiceAsset
            asset\path=Lower(ReadLine(source))
        Wend
        CloseFile source
    EndIf
    Local name$=Lower(path)
    For asset=Each CBVoiceAsset
        If asset\path=name Then
            Local f%
            If FileType("CB-voice.tsv")=1 Then
                f=OpenFile("CB-voice.tsv")
                If f<>0 Then SeekFile f,FileSize("CB-voice.tsv")
            Else
                f=WriteFile("CB-voice.tsv")
            EndIf
            If f<>0 Then
                WriteLine f, FilmLaunchToken+Chr(9)+Str(MilliSecs())+Chr(9)+name
                CloseFile f
            EndIf
            Return
        EndIf
    Next
End Function
