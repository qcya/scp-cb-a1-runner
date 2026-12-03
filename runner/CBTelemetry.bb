; Observer for the original SCP - Containment Breach 1.3.11.
; Entity handles are local identifiers, never passed back into the game.
Global CBSequence%, CBLastSample%, CBGraphFirst%, CBGraphLast%, CBGraphRevision%
Global CBGraphOutside%

; Leave camera projections and gameplay calls in their original order.
Function CBDrawWorld()
	If CBLogOnly Then Return
	RenderWorld()
	CBWorldDraws=CBWorldDraws+1
End Function

Function CBPos$(obj%)
	Local t$ = Chr(9)
	Return Str(EntityX(obj,True))+t+Str(EntityY(obj,True))+t+Str(EntityZ(obj,True))
End Function

Function CBTarget(f%, label$, obj%)
	If obj=0 Then Return
	Local t$ = Chr(9)
	WriteLine f,"target"+t+label+t+CBPos(obj)+t+Str(EntityPitch(obj,True))+t+Str(EntityRoll(obj))+t+Str(EntityVisible(Camera,obj))+t+Str(obj)
End Function

Function CBWriteGraph()
	Local w.WayPoints = First WayPoints
	Local lastw.WayPoints = Last WayPoints
	If w=Null Or lastw=Null Then Return
	Local outside% = (PlayerRoom\RoomTemplate\Name="gatea")
	If w\obj=CBGraphFirst And lastw\obj=CBGraphLast And outside=CBGraphOutside And CBGraphRevision>0 Then Return
	Local f% = WriteFile("CB-map.tsv")
	If f=0 Then Return
	Local t$=Chr(9)
	CBGraphFirst=w\obj
	CBGraphLast=lastw\obj
	CBGraphOutside=outside
	CBGraphRevision=CBGraphRevision+1
	WriteLine f,"graph"+t+Str(CBGraphRevision)+t+RandomSeed
	Local r.Rooms, i%, line$, roomID%, doorID%
	For r=Each Rooms
		If r\obj<>0 Then WriteLine f,"room"+t+Str(r\obj)+t+r\RoomTemplate\Name+t+CBPos(r\obj)
	Next
	For w=Each WayPoints
		If w\obj<>0 And w\room<>Null Then
			roomID=w\room\obj
			doorID=0
			If w\door<>Null Then doorID=w\door\frameobj
			line="way"+t+Str(w\obj)+t+Str(roomID)+t+Str(doorID)+t+CBPos(w\obj)
			For i=0 To 4
				If w\connected[i]<>Null Then line=line+t+Str(w\connected[i]\obj)
			Next
			WriteLine f,line
		EndIf
	Next
	WriteLine f,"end"+t+Str(CBGraphRevision)
	CloseFile f
End Function

Function CBSnapshot()
	If Collider=0 Or Camera=0 Or PlayerRoom=Null Then Return
	Local now%=MilliSecs()
	Local sampleInterval%=75
	If FilmLaunchDifficulty=KETER Then sampleInterval=32
	If now>=CBLastSample And now-CBLastSample<sampleInterval Then Return
	CBLastSample=now
	CBWriteGraph()
	Local f%=WriteFile("CB-telemetry.tsv")
	If f=0 Then Return
	Local t$=Chr(9), sel$="", ci%=0, cd%=0, i%, obj%, r.Rooms=PlayerRoom
	Local d.Doors, w.WayPoints, e.Events, it.Items, n.NPCs, roomID%, slot%
	CBSequence=CBSequence+1
	If SelectedItem<>Null Then sel=SelectedItem\itemtemplate\tempname
	If ClosestItem<>Null Then ci=ClosestItem\collider
	If ClosestDoor<>Null Then cd=ClosestDoor\frameobj
	WriteLine f,"sample"+t+Str(CBSequence)+t+RandomSeed+t+Str(CBGraphRevision)
	If CBOneLifeViolation<>"" Then WriteLine f,"one_life_invalid"+t+CBOneLifeViolation
	WriteLine f,"player"+t+CBPos(Collider)+t+Str(EntityYaw(Collider,True))+t+Str(user_camera_pitch)+t+Str(r\obj)+t+r\RoomTemplate\Name+t+CBPos(Camera)
	WriteLine f,"status"+t+Str(Stamina)+t+Str(BlinkTimer)+t+Str(KillTimer)+t+SelectedEnding+t+Str(InvOpen)+t+sel+t+Str(RemoteDoorOn)+t+Str(WearingGasMask)+t+Str(Contained106)+t+Str(MenuOpen)+t+Str(GodMode)+t+Str(NoClip)+t+Str(Playable)+t+Str(GrabbedEntity)+t+Str(Crouch)+t+Str(MouseSens)+t+Str(InvertMouse)
	WriteLine f,"closest"+t+Str(ci)+t+Str(cd)+t+Str(ClosestButton)
	WriteLine f,"health"+t+Str(Injuries)+t+Str(Bloodloss)
	WriteLine f,"graphics"+t+Str(CBLogOnly)+t+Str(ScreenGamma)+t+Str(CBGammaApplied)+t+Str(SecondaryLightOn)+t+Str(CBWorldDraws)+t+Str(CBIOTick)+t+Str(CBMaskFrames)+t+Str(CBGammaUnderground)+t+Str(CBGammaSurface)
	If Curr106<>Null Then WriteLine f,"scp106"+t+Str(Curr106\State)+t+Str(Curr106\Idle)+t+Str(Achievements(AchvTesla))+t+CBPos(Curr106\Collider)
	If Curr173<>Null Then WriteLine f,"statue"+t+CBPos(Curr173\Collider)+t+Str(Curr173\Idle)
	If CBBackground Then
		WriteLine f,"display"+t+Str(GraphicWidth)+t+Str(GraphicHeight)
		WriteLine f,"input"+t+Str(CBInputKeyDown(17))+t+Str(CBInputKeyDown(30))+t+Str(CBInputKeyDown(31))+t+Str(CBInputKeyDown(32))+t+Str(CBInputKeyDown(42))+t+Str(CBInputMouseDown(1))
	EndIf
	WriteLine f,"hazmat"+t+Str(WearingHazmat)
	WriteLine f,"capability"+t+"106sinkhole"
	For i=0 To MaxItemAmount-1
		If Inventory(i)<>Null Then WriteLine f,"inv"+t+Str(i)+t+Inventory(i)\itemtemplate\tempname
	Next
	For it=Each Items
		If it\Picked=False And it\collider<>0 Then
			Local itemtype$=it\itemtemplate\tempname
			If it\itemtemplate\name="Mastercard" Then itemtype="mastercard"
			If it\itemtemplate\name="Playing Card" Then itemtype="playing_card"
			If it=ClosestItem Or Left(itemtype,3)="key" Or Instr(itemtype,"gasmask")<>0 Or itemtype="hazmatsuit" Or itemtype="hand" Or itemtype="mastercard" Or itemtype="playing_card" Or itemtype="firstaid" Or itemtype="finefirstaid" Then
				Local canSee%=False
				If EntityDistance(Camera,it\collider)<4.0 Then canSee=EntityVisible(Camera,it\collider)
				WriteLine f,"item"+t+Str(it\collider)+t+itemtype+t+CBPos(it\collider)+t+Str(canSee)
			EndIf
		EndIf
	Next
	For e=Each Events
		Select e\EventName
			Case "room2sl","room049","008","room079","gateaentrance","gatea","914","room2ccont","room2tesla","106sinkhole","lockroom173","pocketdimension"
				WriteLine f,"event"+t+e\EventName+t+Str(e\room\obj)+t+Str(e\EventState)+t+Str(e\EventState2)+t+Str(e\EventState3)
		End Select
	Next
	For d=Each Doors
		If d\frameobj<>0 Then
			If EntityDistance(d\frameobj,Collider)<19.0 Then
				roomID=0
				If d\room<>Null Then roomID=d\room\obj
				WriteLine f,"door"+t+Str(d\frameobj)+t+CBPos(d\frameobj)+t+Str(d\open)+t+Str(d\openstate)+t+Str(d\locked)+t+Str(d\KeyCard)+t+Str(d\IsElevatorDoor)+t+Str(roomID)+t+Str(d\Code<>"")
				For i=0 To 1
					If d\buttons[i]<>0 Then WriteLine f,"button"+t+Str(d\frameobj)+t+Str(d\buttons[i])+t+CBPos(d\buttons[i])
				Next
			EndIf
		EndIf
	Next
	For i=0 To 6
		If r\RoomDoors[i]<>Null Then WriteLine f,"roomdoor"+t+Str(i)+t+Str(r\RoomDoors[i]\frameobj)
	Next
	For w=Each WayPoints
		If w\obj<>0 Then
			If EntityDistance(w\obj,Collider)<4.0 Then
				If EntityVisible(Camera,w\obj) Then WriteLine f,"visible"+t+Str(w\obj)
			EndIf
		EndIf
	Next
	Select r\RoomTemplate\Name
		Case "914"
			CBTarget(f,"key",r\Objects[0])
			CBTarget(f,"dial",r\Objects[1])
			CBTarget(f,"input",r\Objects[2])
			CBTarget(f,"output",r\Objects[3])
		Case "room2tesla", "room2tesla_lcz", "room2tesla_hcz"
			CBTarget(f,"coil",r\Objects[1])
			For i=0 To 2
				CBTarget(f,"tesla_arc"+Str(i),r\Objects[i])
			Next
		Case "room2sl"
			CBTarget(f,"lockdown",r\Levers[0])
		Case "room2ccont"
			CBTarget(f,"remote",r\Objects[5])
			CBTarget(f,"secondary_lights",r\Objects[3])
		Case "room049"
			For i=0 To 3
				CBTarget(f,"lift"+Str(i),r\Objects[i])
			Next
			CBTarget(f,"powerfeed",r\Objects[7])
			CBTarget(f,"generator",r\Objects[9])
		Case "008"
			CBTarget(f,"lid",r\Objects[0])
		Case "room079"
			CBTarget(f,"computer",r\Objects[0])
		Case "gateaentrance"
			CBTarget(f,"lift0",r\Objects[0])
		Case "gatea"
			CBTarget(f,"106_emergence",r\Objects[3])
			CBTarget(f,"tunnel",r\Objects[11])
			CBTarget(f,"bridge",r\Objects[4])
	End Select
	For n=Each NPCs
		If n\Collider<>0 Then
			If EntityDistance(Collider,n\Collider)<15 Then
				Local los%=False
				If n\NPCtype=1 Or n\NPCtype=9 Then los=EntityVisible(n\Collider,Camera)
				WriteLine f,"npc"+t+Str(n\NPCtype)+t+CBPos(n\Collider)+t+Str(n\State)+t+Str(n\Idle)+t+Str(los)
			EndIf
		EndIf
	Next
	WriteLine f,"end"+t+Str(CBSequence)
	CloseFile f
End Function
