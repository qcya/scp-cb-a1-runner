; The A1 branch still uses the original CI.ogg channel. Its playback must be
; observed live in every process, including takes driven by a reference tape.
Global CBGateChannel%, CBGateBeganMs%, CBGateHeard%, CBGateDone%, CBGateFault%

Function CBGateAudioRecord(kind$)
    Local path$="CB-gate-audio.tsv", t$=Chr(9), f%
    If kind="requested" Then
        f=WriteFile(path)
        If f=0 Then CBIOFail(-7110) : Return
        WriteLine f,"event"+t+"token"+t+"seed"+t+"tick"+t+"channel"+t+"winmm_ms"+t+"elapsed_ms"
    Else
        f=OpenFile(path)
        If f=0 Then CBIOFail(-7110) : Return
        SeekFile f,FileSize(path)
    EndIf
    Local now%=MilliSecs()
    WriteLine f,kind+t+FilmLaunchToken+t+RandomSeed+t+Str(CBIOTick)+t+Str(CBGateChannel)+t+Str(now)+t+Str(now-CBGateBeganMs)
    CloseFile f
End Function

Function CBGateAudioFail(code%, why$)
    If CBGateFault Then Return
    CBGateFault=True
    CBGateAudioRecord(why)
    CBIOFail(code)
End Function

Function CBGateCIStart(channel%)
    CBGateChannel=channel
    CBGateBeganMs=MilliSecs()
    CBGateHeard=False
    CBGateDone=False
    CBGateFault=False
    CBGateAudioRecord("requested")
    If channel=0 Or channel=-1 Then CBGateAudioFail(-7101,"invalid_channel") : Return
    ; Sample promptly even on machines whose next rendered frame lands after
    ; the whole clip. A valid device may need one mixer quantum to begin.
    While Not ChannelPlaying(channel)
        If MilliSecs()-CBGateBeganMs>=1500 Then CBGateAudioFail(-7102,"never_played") : Return
        Delay 5
    Wend
    CBGateHeard=True
    CBGateAudioRecord("playing")
End Function

Function CBGateCIEnded%(channel%, observedPlaying%)
    If CBIOFault Or CBGateFault Then Return False
    If CBGateDone Then Return True
    If Not CBGateHeard Or channel<>CBGateChannel Then CBGateAudioFail(-7103,"channel_mismatch") : Return False
    ; On reference the supplied value is the live query. On replay it is the
    ; original sample at this exact call site. Once that sample says finished,
    ; wait here for this machine's physical channel to actually stop as well.
    If observedPlaying Then Return False
    Local waitMs%=MilliSecs()
    While ChannelPlaying(channel)
        If MilliSecs()-waitMs>=15000 Then CBGateAudioFail(-7104,"playback_timeout") : Return False
        Delay 5
    Wend
    ; Stock Steam CI.ogg is 4941.678 ms. Refuse a prematurely lost channel,
    ; allowing 241 ms for audio buffering and mixer notification latency.
    If MilliSecs()-CBGateBeganMs<4700 Then CBGateAudioFail(-7105,"stopped_early") : Return False
    CBGateAudioRecord("ended")
    If CBIOFault Then Return False
    CBGateDone=True
    Return True
End Function
