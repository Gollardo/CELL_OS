.ifdef MAPPED
.ifdef PIPELINE
        a       $17,$36,$41
.else
        il      $17,5264
.endif
        il      $18,14592
.else
        il      $17,5248
        il      $18,14464
.endif
        il      $19,8
row:
        il      $20,72
.ifdef PIPELINE
        or      $21,$36,$36
.else
        il      $21,4096
.endif
        il      $22,0
dot:
        lqd     $23,0($21)
        lqd     $24,0($17)
.ifdef MAPPED
        lqd     $33,16($17)
        shufb   $24,$24,$33,$32
.endif
        ai      $21,$21,16
        ai      $17,$17,16
        ai      $20,$20,-1
        fma     $22,$23,$24,$22
        brnz    $20,dot
        rotqbyi $25,$22,8
        fa      $22,$22,$25
        rotqbyi $25,$22,4
        fa      $22,$22,$25
        stqd    $22,0($18)
        ai      $18,$18,16
        ai      $19,$19,-1
        brnz    $19,row
