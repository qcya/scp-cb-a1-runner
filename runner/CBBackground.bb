; Game-local controls. These wrappers never move the system cursor in this mode.
Global CBBackground% = (FileType("CB-background.txt") = 1)
Global CBLiveSequence%, CBLiveAcknowledged%, CBLiveX%, CBLiveY%, CBLiveTotalX%, CBLiveTotalY%
Global CBBurstKind%, CBBurstTarget%, CBBurstOpen%, CBBurstUntil%, CBBurstConsumed%, CBBurstEpoch%
Global CBLiveDX%, CBLiveDY%, CBLivePointer%, CBLoadingActive%
Dim CBLiveKeys%(66), CBLiveKeyUsed%(66), CBLiveButtons%(3), CBLiveButtonUsed%(3)

Function CBBackgroundStep()
    If Not CBBackground Then Return
    CBLiveDX=0 : CBLiveDY=0
    If CBIOReplay Then Return
    Local f%=ReadFile("CB-live-input.bin")
    If f=0 Then Return
    Local sequence%=ReadInt(f)
    If sequence>CBLiveSequence Then
        CBLiveSequence=sequence
        CBLiveX=ReadInt(f) : CBLiveY=ReadInt(f)
        Local totalX%=ReadInt(f), totalY%=ReadInt(f), i%
        CBLiveDX=totalX-CBLiveTotalX : CBLiveDY=totalY-CBLiveTotalY
        CBLiveTotalX=totalX : CBLiveTotalY=totalY
        For i=0 To 66
            CBLiveKeys(i)=ReadInt(f)
        Next
        For i=0 To 3
            CBLiveButtons(i)=ReadInt(f)
        Next
        If Not Eof(f) Then
            Local burstKind%=ReadInt(f), burstTarget%=ReadInt(f), burstOpen%=ReadInt(f)
            Local burstEpoch%=ReadInt(f)
            If burstEpoch<>CBBurstEpoch Then
                CBBurstEpoch=burstEpoch
                CBBurstKind=burstKind : CBBurstTarget=burstTarget : CBBurstOpen=burstOpen
                CBBurstUntil=CBIOTick+60 : CBBurstConsumed=False
            EndIf
        EndIf
    EndIf
    CloseFile f
    If sequence=CBLiveSequence And sequence<>CBLiveAcknowledged Then
        Local ack%=WriteFile("CB-live-ack.txt")
        If ack<>0 Then
            WriteLine ack,Str(sequence)
            CloseFile ack
            CBLiveAcknowledged=sequence
        EndIf
    EndIf
End Function

; One tick of click input, consumed only by the original in-range selection.
Function CBWorldClick%(kind%,target%,doorOpen%=0)
    If FilmLaunchDifficulty<>KETER Then Return False
    Local hit%=False
    If CBBurstKind=kind And CBBurstTarget=target And CBBurstOpen=doorOpen And (Not CBBurstConsumed) Then
        If CBIOTick<=CBBurstUntil And (Not InvOpen) And (Not MenuOpen) And BlinkTimer>=0 And Playable Then
            hit=True
            CBBurstConsumed=True
        EndIf
    EndIf
    Return CBTapeInt(8900+kind,hit)
End Function

Function CBInputKeyDown%(key%)
    If Not CBBackground Then Return KeyDown(key)
    If key<0 Or key>66 Then Return 0
    Return CBLiveKeys(key) And 1
End Function

Function CBInputKeyHit%(key%)
    If Not CBBackground Then Return KeyHit(key)
    If key<0 Or key>66 Then Return 0
    Local count%=CBLiveKeys(key) Shr 1, hit%=count-CBLiveKeyUsed(key)
    CBLiveKeyUsed(key)=count
    Return hit
End Function

Function CBInputMouseDown%(button%)
    If Not CBBackground Then Return MouseDown(button)
    If button<1 Or button>3 Then Return 0
    Return CBLiveButtons(button) And 1
End Function

Function CBInputMouseHit%(button%)
    If Not CBBackground Then Return MouseHit(button)
    If button<1 Or button>3 Then Return 0
    Local count%=CBLiveButtons(button) Shr 1, hit%=count-CBLiveButtonUsed(button)
    CBLiveButtonUsed(button)=count
    Return hit
End Function

Function CBInputMouseX%()
    If Not CBBackground Then Return MouseX()
    Return CBLiveX
End Function

Function CBInputMouseY%()
    If Not CBBackground Then Return MouseY()
    Return CBLiveY
End Function

Function CBInputMouseXSpeed%()
    If Not CBBackground Then Return MouseXSpeed()
    Local delta%=CBLiveDX
    CBLiveDX=0
    Return delta
End Function

Function CBInputMouseYSpeed%()
    If Not CBBackground Then Return MouseYSpeed()
    Local delta%=CBLiveDY
    CBLiveDY=0
    Return delta
End Function

Function CBInputMouseZ%()
    If Not CBBackground Then Return MouseZ()
    Return 0
End Function

Function CBInputMouseZSpeed%()
    If Not CBBackground Then Return MouseZSpeed()
    Return 0
End Function

Function CBBackgroundLoadingPoll()
    If (Not CBBackground) Or (Not CBIOStarted) Or CBIOReplay Then Return
    CBBackgroundStep()
    If Not CBLoadingActive Then
        ; A blink pressed before the loading screen is not a continue press.
        CBInputKeyHit(57)
        Local marker%=WriteFile("CB-loading.tsv")
        If marker<>0 Then
            WriteLine marker,FilmLaunchToken+Chr(9)+Str(CBIOTick)
            CloseFile marker
            CBLoadingActive=True
        EndIf
    EndIf
    Delay 5
End Function

Function CBBackgroundLoadingDone()
    If Not CBLoadingActive Then Return
    CBLoadingActive=False
    DeleteFile "CB-loading.tsv"
End Function

Function CBInputGetKey%()
    If Not CBBackground Then Return GetKey()
    If Not CBLoadingActive Then Return 0
    If CBInputKeyHit(57) Then Return 32
    Return 0
End Function

Function CBInputGetMouse%()
    If Not CBBackground Then Return GetMouse()
    Return 0
End Function

Function CBInputMoveMouse(x%,y%)
    If Not CBBackground Then MoveMouse x,y
End Function

Function CBInputShowPointer()
    If Not CBBackground Then ShowPointer() : Return
    CBLivePointer=True
End Function

Function CBInputHidePointer()
    If Not CBBackground Then HidePointer() : Return
    CBLivePointer=False
End Function

Function CBBackgroundDrawPointer()
    If (Not CBBackground) Or (Not CBLivePointer) Then Return
    Local x%=CBLiveX, y%=CBLiveY, i%
    Color 0,0,0
    Line x-1,y-1,x-1,y+19
    Line x-1,y+19,x+6,y+13
    Line x+6,y+13,x+14,y+13
    Line x+14,y+13,x-1,y-1
    Color 255,255,255
    For i=0 To 12
        Line x,y+i,x+i,y+i
    Next
    For i=13 To 17
        Line x,y+i,x+17-i,y+i
    Next
End Function
