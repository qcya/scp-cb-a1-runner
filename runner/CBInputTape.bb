; Input and environment replay for fresh one-life filming runs. The tape holds
; observed query results. Actor coordinates and outcomes are never restored.
Global CBIO%, CBIOReplay%, CBIOTick%, CBIOFault%, CBIOCount%, CBIOStarted%
Global CBIOPrefixTick%, CBIORecording%
Global CBPocketSeed%

Function CBIOStatus(kind$,where%)
    Local f%=WriteFile("CB-tape-status.tsv")
    If f=0 Then Return
    WriteLine f,kind+Chr(9)+FilmLaunchToken+Chr(9)+Str(CBIOTick)+Chr(9)+Str(where)+Chr(9)+Str(CBIOCount)
    CloseFile f
End Function

Function CBIOFail(where%)
    If CBIOFault Then Return
    CBIOFault=True
    CBRaceArmed=False
    CBIOStatus("diverged",where)
End Function

Function CBIOBegin()
    CBIOStarted=True : CBIOCount=0 : CBIOTick=0 : CBIOFault=False
    CBIOReplay=(FileType("CB-reference.bin")=1)
    If CBIOReplay Then
        CBIO=ReadFile("CB-reference.bin")
        If CBIO=0 Then CBIOFail(-1) : Return
        If ReadInt(CBIO)<>$43425432 Then CBIOFail(-1) : Return
        If FileType("CB-prefix.txt")=1 Then
            Local prefix%=ReadFile("CB-prefix.txt")
            If prefix=0 Then CBIOFail(-10) : Return
            CBIOPrefixTick=Int(ReadLine(prefix))
            CloseFile prefix
            If CBIOPrefixTick<1 Or (Not CBBackground) Then CBIOFail(-10) : Return
            CBIORecording=WriteFile("CB-take.bin")
            If CBIORecording=0 Then CBIOFail(-10) : Return
            WriteInt CBIORecording,$43425432
        EndIf
    Else
        CBIO=WriteFile("CB-take.bin")
        If CBIO=0 Then CBIOFail(-1) : Return
        WriteInt CBIO,$43425432
    EndIf
    Local config%=WriteFile("CB-scene.tsv"), tab$=Chr(9)
    If config=0 Then CBIOFail(-8) : Return
    WriteLine config,FilmLaunchToken+tab+RandomSeed+tab+Str(CBTakeSeed)+tab+Str(Abs(Int(PerfectRNG)))+tab+Str(Abs(Int(IntroEnabled)))
    CloseFile config
    If CBTakeSeed<>173 Or GuaranteedOmni Or IntroEnabled Then CBIOFail(-8) : Return
    ; A new reference uses the game clock for the original RNG. Replay
    ; uses the seed observed in that reference, along with its inputs.
    CBPocketSeed = GetRandomSeed() Xor CBTakeSeed
    Local initialSeed%=MilliSecs()
    If (Not CBIOReplay) And FileType("CB-roll-seed.txt")=1 Then
        Local seedFile%=ReadFile("CB-roll-seed.txt")
        If seedFile=0 Then CBIOFail(-11) : Return
        initialSeed=Int(ReadLine(seedFile))
        CloseFile seedFile
    EndIf
    If Not PerfectRNG Then SeedRnd CBTapeInt(-9,initialSeed)
    CBIOStatus("active",0)
End Function

Function CBTapeInt%(site%,live%)
    If CBIO=0 Or CBIOFault Then Return live
    CBIOCount=CBIOCount+1
    If CBIOReplay Then
        If Eof(CBIO) Then CBIOFail(site) : Return live
        If ReadInt(CBIO)<>site Then CBIOFail(site) : Return live
        If Eof(CBIO) Then CBIOFail(site) : Return live
        Local recorded%=ReadInt(CBIO)
        If CBIORecording<>0 Then WriteInt CBIORecording,site : WriteInt CBIORecording,recorded
        Return recorded
    EndIf
    WriteInt CBIO,site : WriteInt CBIO,live
    Return live
End Function

Function CBTapeFloat#(site%,live#)
    If CBIO=0 Or CBIOFault Then Return live
    CBIOCount=CBIOCount+1
    If CBIOReplay Then
        If Eof(CBIO) Then CBIOFail(site) : Return live
        If ReadInt(CBIO)<>site Then CBIOFail(site) : Return live
        If Eof(CBIO) Then CBIOFail(site) : Return live
        Local recorded#=ReadFloat(CBIO)
        If CBIORecording<>0 Then WriteInt CBIORecording,site : WriteFloat CBIORecording,recorded
        Return recorded
    EndIf
    WriteInt CBIO,site : WriteFloat CBIO,live
    Return live
End Function

Function CBIOStep()
    If CBIORecording<>0 And (Not CBIOFault) Then
        If CBIOTick=CBIOPrefixTick Then
            CloseFile CBIO
            CBIO=CBIORecording : CBIORecording=0 : CBIOReplay=False
            CBIOStatus("handoff",CBTakeLastTrace)
        EndIf
    EndIf
    CBBackgroundStep()
    If CBIO=0 Or CBIOFault Then Return
    If CBInputKeyDown(63) Then CBOneLifeReject("manual save key") : CBIOFail(-7) : Return
    CBIOTick=CBIOTick+1
    If CBTapeInt(-2,CBIOTick)<>CBIOTick Then CBIOFail(-2) : Return
    Local x%=CBTapeInt(-4,CBInputMouseX()), y%=CBTapeInt(-5,CBInputMouseY()), pointer%=CBTapeInt(-6,CBInputKeyDown(66) Or InvOpen Or MenuOpen)
    If CBIOReplay And pointer Then
        If CBBackground Then
            CBLiveX=x : CBLiveY=y
        Else
            MoveMouse x,y
        EndIf
    EndIf
End Function

Function CBIOFinish()
    If CBIO=0 Or CBIOFault Then Return
    If CBTapeInt(-3,CBIOTick)<>CBIOTick Then CBIOFail(-3) : Return
    If CBIOReplay Then
        If Not Eof(CBIO) Then CBIOFail(-3) : Return
    EndIf
    CloseFile CBIO : CBIO=0
    CBIOStatus("finished",0)
End Function

; Gameplay draws are a function of fixed scene seed, logical step, source site,
; invocation number at that site and native argument bounds. Unrelated cosmetic
; calls do not advance the next gameplay decision. Map creation retains its
; seeded original generator before CBIOBegin.
Dim CBDrawFrame%(8192), CBDrawAtSite%(8192)
Function CBEnterDraw%(site%)
    Local previous%=RndSeed()
    If CBDrawFrame(site)<>CBIOTick+1 Then CBDrawFrame(site)=CBIOTick+1 : CBDrawAtSite(site)=0
    CBDrawAtSite(site)=CBDrawAtSite(site)+1
    SeedRnd CBTakeMix(CBTakeMix(CBTakeSeed,site),CBTakeMix(CBIOTick+1,CBDrawAtSite(site)))
    Return previous
End Function
; Keep the route draw on a stream shared by the fixed map and scene seeds.
; The original bounds, case table and loot stream stay independent.
Function CBPocketRand%(site%,lower%,upper%=1)
    If PerfectRNG Then Return CBGameRand(site,lower,upper)
    Local prior%=RndSeed()
    SeedRnd CBPocketSeed
    Local picked%=Rand(lower,upper)
    CBPocketSeed=RndSeed()
    SeedRnd prior
    Return CBTapeInt(site,picked)
End Function

Function CBGameRand%(site%,lower%,upper%=1)
    If Not CBIOStarted Then Return Rand(lower,upper)
    Local backup%=CBEnterDraw(site)
    Local value%=Rand(lower,upper)
    SeedRnd backup
    Return CBTapeInt(site,value)
End Function
Function CBGameRnd#(site%,lower#,upper#=0)
    If Not CBIOStarted Then Return Rnd(lower,upper)
    Local backup%=CBEnterDraw(site)
    Local value#=Rnd(lower,upper)
    SeedRnd backup
    Return CBTapeFloat(site,value)
End Function
