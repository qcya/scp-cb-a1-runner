; Wall clock from the first active gameplay frame to the original A1 assignment.
; The recorded wall time and the displayed inventory-paused timer are separate.
Global CBRaceArmed%, CBRaceStarted%, CBRaceStartMs%, CBRaceRoom$
Global CBOneLifeViolation$
Global CBInvClockPaused%, CBInvClockOpened%, CBInvClockTotal%, CBTimerFinal%
Global CBEndingVoice%, CBEndingStatMs%

Function CBRaceActiveMs%(now%)
    Local paused%=CBInvClockTotal
    If CBInvClockPaused Then paused=paused+(now-CBInvClockOpened)
    Return Max(0,now-CBRaceStartMs-paused)
End Function

Function CBTimerStamp(kind$, now%)
    Local f%, t$=Chr(9)
    If kind="start" Then
        f=WriteFile("CB-speedrun-clock.tsv")
        If f<>0 Then WriteLine f,"event"+t+"token"+t+"winmm_ms"+t+"active_ms"
    Else
        f=OpenFile("CB-speedrun-clock.tsv")
        If f<>0 Then SeekFile f,FileSize("CB-speedrun-clock.tsv")
    EndIf
    If f=0 Then Return
    WriteLine f,kind+t+FilmLaunchToken+t+Str(now)+t+Str(CBRaceActiveMs(now))
    CloseFile f
End Function

Function CBUpdateInventoryTimer()
    If Not (CBRaceStarted And CBRaceArmed) Then Return
    If InvOpen And (Not CBInvClockPaused) Then
        CBInvClockOpened=MilliSecs()
        CBInvClockPaused=True
        CBTimerStamp("pause",CBInvClockOpened)
    ElseIf (Not InvOpen) And CBInvClockPaused Then
        Local now%=MilliSecs()
        CBInvClockTotal=CBInvClockTotal+now-CBInvClockOpened
        CBInvClockPaused=False
        CBTimerStamp("resume",now)
    EndIf
End Function

Function CBTimerLabel$(ms%)
    Local minutes$=Str(Int(ms/60000))
    If Len(minutes)<2 Then minutes="0"+minutes
    Return minutes+":"+Right("00"+Str((ms/1000) Mod 60),2)+"."+Right("000"+Str(ms Mod 1000),3)
End Function

Function CBDrawRaceTimer()
    If Not CBRaceStarted Or MainMenuOpen Or CBOneLifeViolation<>"" Then Return
    Local ms%=CBTimerFinal
    If ms<0 Then ms=CBRaceActiveMs(MilliSecs())
    Local label$=CBTimerLabel(ms)
    Local margin%=Max(8,Int(GraphicHeight*0.014))
    SetFont Font3
    Local x%=GraphicWidth-margin-StringWidth(label)
    Color 0,0,0
    Text x+1,margin+1,label
    Color 255,255,255
    Text x,margin,label
    SetFont Font1
End Function
Global CBFrameLimit%, CBFrameStride%, CBFrameTicks%, CBFrameNumber%
Global CBFrameClock%, CBFrameFolder$, CBFrameStream%

Function CBClockStamp(kind$, nativeMs%)
	Local f%=OpenFile("CB-clock.tsv")
	If f=0 Then Return
	SeekFile f,FileSize("CB-clock.tsv")
	WriteLine f,kind+Chr(9)+RandomSeed+Chr(9)+Str(nativeMs)
	CloseFile f
End Function

Function CBRecordPixels()
	If CBRaceStarted=False Or MainMenuOpen Then Return
	Local finished%=SelectedEnding="A1"
	If finished And CBFrameStream And FilmLaunchDifficulty=KETER Then
		finished=False
		If CBEndingStatMs<>0 And CBEndingVoice<>0 Then
			If MilliSecs()-CBEndingStatMs>=2000 And (Not ChannelPlaying(CBEndingVoice)) Then finished=True
		EndIf
	EndIf
	If CBFrameClock<>0 Then
		WriteLine CBFrameClock,Str(CBIOTick)+Chr(9)+Str(MilliSecs())
		If finished Then
			CloseFile CBFrameClock
			CBFrameClock=0
		EndIf
	EndIf
	If CBFrameLimit=0 Then Return
	CBFrameTicks=CBFrameTicks+1
	If ((CBFrameTicks-1) Mod CBFrameStride)<>0 Then Return
	If CBFrameStream Then
		Local exported%=CallDLL("CBRender.dll","CBGrabFrame")
		If exported<>1 Or finished Or CBFrameNumber+1>=CBFrameLimit Then
			If finished And exported=1 And CBEndingStatMs<>0 Then
				Local ending%=WriteFile("CB-ending.tsv")
				If ending<>0 Then
					WriteLine ending,FilmLaunchToken+Chr(9)+Str(CBTimerFinal)+Chr(9)+CBTimerLabel(CBTimerFinal)+Chr(9)+Str(CBEndingStatMs)+Chr(9)+Str(MilliSecs())
					CloseFile ending
				EndIf
			EndIf
			Local done%=WriteFile("CB-render-finished.tsv")
			If done<>0 Then
				WriteLine done,FilmLaunchToken+Chr(9)+Str(CBFrameNumber+1)+Chr(9)+Str(exported)
				CloseFile done
			EndIf
			CBFrameLimit=0
		EndIf
		CBFrameNumber=CBFrameNumber+1
		Return
	EndIf
	Local ts%=MilliSecs(), name$=CBFrameFolder+"\f"+Right("000000"+Str(CBFrameNumber),6)+".bmp"
	If SaveBuffer(BackBuffer(),name) Then
		Local index$=CBFrameFolder+"\frames.tsv", f%=OpenFile(index)
		If f<>0 Then
			SeekFile f,FileSize(index)
			WriteLine f,Str(CBFrameNumber)+Chr(9)+Str(ts)+Chr(9)+Str(CBIOTick)
			CloseFile f
		EndIf
	EndIf
	CBFrameNumber=CBFrameNumber+1
	If CBFrameNumber>=CBFrameLimit Then CBFrameLimit=0
End Function

Function CBRaceArm()
	CBRaceArmed=True
	CBRaceStarted=False
	CBRaceRoom=""
	CBInvClockPaused=False
	CBInvClockTotal=0
	CBTimerFinal=-1
	CBEndingVoice=0
	CBEndingStatMs=0
	Local ck%=WriteFile("CB-clock.tsv")
	If ck<>0 Then
		WriteLine ck,"event"+Chr(9)+"seed"+Chr(9)+"winmm_ms"
		CloseFile ck
	EndIf
	CBFrameLimit=0
	CBFrameStream=False
	CBFrameTicks=0
	CBFrameNumber=0
	If CBFrameClock<>0 Then CloseFile CBFrameClock
	CBFrameClock=WriteFile("CB-frame-clock.tsv")
	If CBFrameClock<>0 Then WriteLine CBFrameClock,"tick"+Chr(9)+"winmm_ms"
	If FileType("CB-frame-capture.txt")=1 Then
		Local cfg%=ReadFile("CB-frame-capture.txt")
		If cfg<>0 Then
			CBFrameLimit=Max(0,Min(72000,Int(ReadLine(cfg))))
			CBFrameStride=Max(1,Int(ReadLine(cfg)))
			CloseFile cfg
		EndIf
		If CBFrameLimit>0 Then
			If FileType("CB-frames")=0 Then CreateDir "CB-frames"
			CBFrameFolder="CB-frames\"+FilmLaunchToken
			CreateDir CBFrameFolder
			Local idx%=WriteFile(CBFrameFolder+"\frames.tsv")
			If idx<>0 Then
				WriteLine idx,"frame"+Chr(9)+"winmm_ms"+Chr(9)+"tick"
				CloseFile idx
			EndIf
		EndIf
	EndIf
	If FileType("CB-render-pipe.txt")=1 Then
		CBFrameLimit=72000
		CBFrameStride=1
		CBFrameStream=True
	EndIf
	Local f%=WriteFile("CB-race.tsv")
	If f<>0 Then
		WriteLine f,"event"+Chr(9)+"wall_ms"+Chr(9)+"seed"+Chr(9)+"value"
		CloseFile f
	EndIf
    If CBOneLifeViolation<>"" Then
        CBRaceRecord("invalid",0,CBOneLifeViolation)
        CBRaceArmed=False
    EndIf
End Function

Function CBRaceRecord(kind$, ms%, value$)
	Local f%=OpenFile("CB-race.tsv")
	If f=0 Then Return
	SeekFile f,FileSize("CB-race.tsv")
	WriteLine f,kind+Chr(9)+Str(ms)+Chr(9)+RandomSeed+Chr(9)+value
	CloseFile f
End Function

Function CBRaceFrame()
	If CBRaceArmed=False Or PlayerRoom=Null Then Return
    If CBRaceStarted And KillTimer<0 And SelectedEnding<>"A1" Then
        CBOneLifeReject("death")
        Return
    EndIf
	If IntroEnabled Or SelectedDifficulty<>difficulties(FilmLaunchDifficulty) Or UsedConsole Or Contained106 Or GodMode Or NoClip Or InfiniteStamina Then
		CBRaceRecord("invalid",0,"settings or state changed")
		CBRaceArmed=False
		Return
	EndIf
	If CBRaceStarted=False Then
		If Playable=False Or MenuOpen Or InvOpen Then Return
		If PlayerRoom\RoomTemplate\Name<>"start" Then CBRaceArmed=False : Return
		CBRaceStarted=True
		CBRaceStartMs=MilliSecs()
		CBClockStamp("start",CBRaceStartMs)
		CBTimerStamp("start",CBRaceStartMs)
		CBRaceRecord("start",0,PlayerRoom\RoomTemplate\Name)
	EndIf
	If PlayerRoom\RoomTemplate\Name<>CBRaceRoom Then
		CBRaceRoom=PlayerRoom\RoomTemplate\Name
		CBRaceRecord("room",MilliSecs()-CBRaceStartMs,CBRaceRoom)
	EndIf
End Function

Function CBRaceA1()
	If CBRaceStarted And CBRaceArmed And SelectedEnding="A1" And Contained106=False Then
		Local endMs%=MilliSecs()
		CBClockStamp("finish",endMs)
		CBTimerFinal=CBRaceActiveMs(endMs)
		CBTimerStamp("finish",endMs)
		CBRaceRecord("finish",endMs-CBRaceStartMs,"A1")
		CBRaceArmed=False
	EndIf
End Function

Function CBOneLifeReject(action$)
    If CBOneLifeViolation="" Then CBOneLifeViolation=action
    If CBRaceArmed Then CBRaceRecord("invalid",0,CBOneLifeViolation)
    CBRaceArmed=False
End Function

Function CBOneLifeSaveKey%()
    If KeyHit(KEY_SAVE) Then CBOneLifeReject("save key")
    Return False
End Function
