; Film rehearsal runs at 60 logical updates per simulated second. Real A1 timing
; is still recorded by CB-clock.tsv and never derived from the rehearsal tick.
Global CBTakeTick%, CBTakeActive%, CBTakePriorRnd%, CBTakeTraceFile%, CBTakeLastTrace%
Global CBPaceAnchor%, CBPaceFrames%, CBPaceRate%

Function CBPaceFrame(rate%)
    Local now%=MilliSecs(), due%=1000*(CBPaceFrames+1)/rate
    ; Schedule each frame from an absolute deadline. A small oversleep in
    ; one Windows wait should not accrue on every 60 Hz simulation update.
    If rate<>CBPaceRate Or now<CBPaceAnchor Or due>300000 Or now-CBPaceAnchor-due>75 Then
        CBPaceAnchor=now
        CBPaceFrames=0
        CBPaceRate=rate
        due=1000/rate
    EndIf
    CBPaceFrames=CBPaceFrames+1
    Local wait%=CBPaceAnchor+due-now
    If wait>0 Then Delay wait
End Function

Function CBTakeMix%(base%,value%)
    ; Avalanche adjacent tick values using the game's 32-bit integer operations.
    Local v%=((base Xor value)*1664525+1013904223) And $7FFFFFFF
    v=(v Xor (v Shr 16)) And $7FFFFFFF
    If v=0 Then v=1
    Return v
End Function

Function CBTakeTimeSeed%(site%)
    If CBTakeSeed=0 Then CBTakeSeed=173
    Return CBTakeMix(CBTakeSeed,site)
End Function

Function CBTakeBegin()
    CBTakeTick=0
    CBTakeLastTrace%=-1
    CBTakeActive=(CBTakeSeed<>0)
    If CBTakeTraceFile<>0 Then CloseFile CBTakeTraceFile : CBTakeTraceFile=0
    If CBTakeActive Then
        CBTakeTraceFile=WriteFile("CB-173-take.tsv")
        If CBTakeTraceFile<>0 Then
            WriteLine CBTakeTraceFile,"tick"+Chr(9)+"take"+Chr(9)+"seed"+Chr(9)+"map"+Chr(9)+"room"+Chr(9)+"px"+Chr(9)+"py"+Chr(9)+"pz"+Chr(9)+"yaw"+Chr(9)+"pitch"+Chr(9)+"blink"+Chr(9)+"x173"+Chr(9)+"y173"+Chr(9)+"z173"+Chr(9)+"idle173"+Chr(9)+"world"
        EndIf
    EndIf
End Function

Function CBTakeNPCStart()
    If Not CBTakeActive Then Return
    CBTakePriorRnd=RndSeed()
    SeedRnd CBTakeMix(CBTakeSeed,CBTakeTick Xor 173)
End Function

Function CBTakeNPCEnd()
    If CBTakeActive Then SeedRnd CBTakePriorRnd
End Function

Function CBTakeNow%()
    Return 1000000 + Int(CBIOTick/60.0*1000.0)
End Function

Function CBWorldState%()
    ; Hash stable gameplay values, not engine allocation handles or wall time.
    Local h%=216613626, n.NPCs, d.Doors, ev.Events, i%, name$, j%
    For n=Each NPCs
        h=(h Xor n\NPCtype)*16777619
        If n\Collider<>0 Then
            h=(h Xor Int(EntityX(n\Collider,True)*1000))*16777619
            h=(h Xor Int(EntityY(n\Collider,True)*1000))*16777619
            h=(h Xor Int(EntityZ(n\Collider,True)*1000))*16777619
        EndIf
        h=(h Xor Int(n\State*100))*16777619
        h=(h Xor Int(n\Idle))*16777619
    Next
    For d=Each Doors
        h=(h Xor Int(d\openstate*100))*16777619
        h=(h Xor d\open)*16777619 : h=(h Xor d\locked)*16777619
    Next
    For ev=Each Events
        h=(h Xor Int(ev\EventState*100))*16777619
        h=(h Xor Int(ev\EventState2*100))*16777619
        h=(h Xor Int(ev\EventState3*100))*16777619
    Next
    For i=0 To MaxItemAmount-1
        h=(h Xor i)*16777619
        If Inventory(i)<>Null Then
            name=Inventory(i)\itemtemplate\tempname
            For j=1 To Len(name) : h=(h Xor Asc(Mid(name,j,1)))*16777619 : Next
        EndIf
    Next
    Return (h Xor WearingGasMask)*16777619
End Function

Function CBTakeSample()
    If (Not CBTakeActive) Or CBTakeTraceFile=0 Then Return
    If CBTakeTick=CBTakeLastTrace Then Return
    If PlayerRoom=Null Or Curr173=Null Then Return
    If Collider=0 Or Curr173\Collider=0 Then Return
    Local t$=Chr(9),r$=PlayerRoom\RoomTemplate\Name,n%=Curr173\Collider
    CBTakeLastTrace=CBTakeTick
    WriteLine CBTakeTraceFile,Str(CBTakeTick)+t+FilmLaunchToken+t+Str(CBTakeSeed)+t+RandomSeed+t+r+t+CBPos(Collider)+t+Str(EntityYaw(Collider,True))+t+Str(user_camera_pitch)+t+Str(BlinkTimer)+t+CBPos(n)+t+Str(Curr173\Idle)+t+Str(CBWorldState())
    If KillTimer<0 Then CBTakeEnd()
End Function

Function CBTakeEnd()
    If CBTakeTraceFile<>0 Then CloseFile CBTakeTraceFile : CBTakeTraceFile=0
    CBTakeActive=False
End Function

; Called at the guard's actual exit, immediately before the stock 2.5-unit test.
Function CBIntro173Receipt()
    Local f%=WriteFile("CB-intro173.tsv")
    If f=0 Then Return
    Local d#=EntityDistance(Curr173\Collider,Collider),h#=Abs(EntityY(Collider)-EntityY(Curr173\Collider)),action$="clear",t$=Chr(9)
    If d<2.5 And h<1.0 Then action="contact"
    WriteLine f,"event"+t+"run"+t+"map"+t+"winmm_ms"+t+"distance"+t+"height_gap"+t+"action"
    WriteLine f,"guard_exit"+t+FilmLaunchToken+t+RandomSeed+t+Str(MilliSecs())+t+Str(d)+t+Str(h)+t+action
    CloseFile f
End Function
