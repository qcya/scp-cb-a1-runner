; Optional Chinese labels, loaded as glyph images for the legacy renderer.
Type CBLabel
    Field key$
    Field picture%
    Field asset$
End Type
Global CBLocaleLoaded%, CBLocaleReady%

Type CBUnmappedLabel
    Field key$
End Type

Function CBLocaleMissing(key$)
    For prior.CBUnmappedLabel=Each CBUnmappedLabel
        If prior\key=key Then Return
    Next
    prior=New CBUnmappedLabel
    prior\key=key
    Local f%
    If FileType("CB-locale-unmapped.tsv")=1 Then
        f=OpenFile("CB-locale-unmapped.tsv")
        If f<>0 Then SeekFile f,FileSize("CB-locale-unmapped.tsv")
    Else
        f=WriteFile("CB-locale-unmapped.tsv")
    EndIf
    If f<>0 Then
        WriteLine f,Str(CBIOTick)+Chr(9)+key
        CloseFile f
    EndIf
End Function

Function CBLocaleDraw%(key$, x%, y%, trailing$="")
    If key="Hold "+KeyName(KEY_SPRINT)+" to run." Then Return True
    If key="Press "+KeyName(KEY_SPRINT)+" to run." Then Return True
    If key="Press "+KeyName(KEY_INV)+" to open the inventory." Then Return True
    If key="Press "+KeyName(KEY_BLINK)+" to blink." Then Return True
    Select key
        Case "This seed is beatable.", "This seed is 100%-completable.", "This seed is not beatable.", "This seed is not 100%-completable."
            Return True
    End Select
    If Not CBLocaleLoaded Then
        CBLocaleLoaded=True
        Local index%=ReadFile("Data\CB-locale.txt")
        If index<>0 Then
            CBLocaleReady=True
            While Not Eof(index)
                Local labelKey$=ReadLine(index), asset$=ReadLine(index)
                If labelKey<>"" And asset<>"" Then
                    Local row.CBLabel=New CBLabel
                    row\key=labelKey
                    row\asset="GFX\CB-locale\"+asset
                EndIf
            Wend
            CloseFile index
        EndIf
    EndIf
    Local label.CBLabel
    For label=Each CBLabel
        If label\key=key Then
            If label\picture=0 Then
                If FileType(label\asset)<>1 Then Return False
                label\picture=LoadImage(label\asset)
                If label\picture=0 Then Return False
                Local scale#=GraphicHeight/2160.0
                If scale<>1.0 Then ScaleImage label\picture,scale,scale
            EndIf
            If trailing<>"" Then
                DrawImage label\picture,x,y
                Text x+ImageWidth(label\picture)+4,y,trailing
            Else
                DrawImage label\picture,x-ImageWidth(label\picture)/2,y
            EndIf
            Return True
        EndIf
    Next
    If CBLocaleReady Then CBLocaleMissing(key) : Return True
    Return False
End Function

Function CBEndingLine(key$, original$, value$, x%, y%)
    If Not CBLocaleDraw("ending:"+key,x,y,value) Then Text x,y,original+value
End Function
