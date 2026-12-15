/* Q07-07. One command = a consecutive range of 4-row blocks and 4
 * activation vectors, all big-endian FP32. Mode 1: 896. Mode 2: 4864.
 * PPE publishes aligned addresses once. Only output_body is writable.
 * LS (end exclusive): text < 4096, X [4096,81920), W0 [81920,159744),
 * W1 [163840,241664), Y [245760,245824). One GET is at most 16384 B.
 * Tags 0 and 1 alternate. PUT uses tag 2 and is drained before reuse. */
.macro quad_get hi,lo,addr
        or      $65,\lo,\lo
        or      $66,\addr,\addr
        il      $67,0x40
        il      $68,14336
        ceqi    $69,$54,1
        brnz    $69,.Ltail\@
        il      $68,16384
.rept 4
        wrch    $16,$66
        wrch    $17,\hi
        wrch    $18,$65
        wrch    $19,$68
        wrch    $20,$37
        wrch    $21,$67
        a       $65,$65,$68
        a       $66,$66,$68
.endr
        il      $68,12288
.Ltail\@:
        wrch    $16,$66
        wrch    $17,\hi
        wrch    $18,$65
        wrch    $19,$68
        wrch    $20,$37
        wrch    $21,$67
.endm

/* Gather one horizontal sum per position. Pairwise reduction matches
 * the classifier: (lane0 + lane2) + (lane1 + lane3). */
.macro pack_four aa,bb,cc,dd,off
        shufb   $104,\aa,\bb,$112
        shufb   $105,\aa,\bb,$113
        shufb   $106,\cc,\dd,$112
        shufb   $107,\cc,\dd,$113
        fa      $108,$104,$105
        fa      $109,$106,$107
        shufb   $110,$108,$109,$114
        shufb   $111,$108,$109,$115
        fa      $110,$110,$111
        stqd    $110,\off($63)
.endm

.ifdef QWEN_PACKED
.include "qwen/stream/packed.inc"
.endif

quad:
        shli    $27,$5,8
        rotmi   $27,$27,-16
        andi    $5,$5,255
        il      $55,3584
        il      $56,224
        ceqi    $69,$54,1
        brnz    $69,quad_width
        il      $55,19456
        il      $56,1216
quad_width:
        shli    $28,$27,6
        a       $28,$28,$53
.ifdef QWEN_PACKED
        packed_setup
.else
        mpy     $27,$27,$55
        shli    $27,$27,2
        a       $27,$27,$31
        shli    $57,$55,2
.endif
        il      $37,0
        il      $38,1
        ila     $35,81920
        ila     $60,245760
        il      $61,4096
        il      $62,4
        ila     $63,245760
        lqr     $112,quad_lo
        lqr     $113,quad_hi
        lqr     $114,quad_even
        lqr     $115,quad_odd
        quad_get $50,$51,$61
.ifdef QWEN_PACKED
        packed_fetch
.else
        quad_get $30,$27,$35
.endif
        a       $27,$27,$57
quad_repeat:
        wrch    $22,$38
        wrch    $23,$12
        rdch    $16,$24
        or      $72,$35,$35
        ai      $5,$5,-1
        brz     $5,quad_compute
        xor     $35,$35,$60
        xori    $37,$37,1
        xori    $38,$38,3
.ifdef QWEN_PACKED
        packed_fetch
.else
        quad_get $30,$27,$35
.endif
        a       $27,$27,$57
quad_compute:
.ifdef QWEN_PACKED
        packed_unpack
.endif
        a       $73,$72,$55
        a       $74,$73,$55
        a       $75,$74,$55
        or      $76,$61,$61
        a       $77,$76,$55
        a       $78,$77,$55
        a       $79,$78,$55
        or      $70,$56,$56
.irp sum,80,81,82,83,84,85,86,87,88,89,90,91,92,93,94,95
        il      $\sum,0
.endr
quad_dot:
        lqd     $96,0($72)
        lqd     $100,0($76)
        lqd     $101,0($77)
        lqd     $102,0($78)
        lqd     $103,0($79)
        lqd     $97,0($73)
        lqd     $98,0($74)
        lqd     $99,0($75)
        ai      $70,$70,-1
        ai      $72,$72,16
        ai      $76,$76,16
        fma     $80,$96,$100,$80
        ai      $77,$77,16
        fma     $81,$96,$101,$81
        ai      $78,$78,16
        fma     $82,$96,$102,$82
        ai      $79,$79,16
        fma     $83,$96,$103,$83
        ai      $73,$73,16
        fma     $84,$97,$100,$84
        fma     $85,$97,$101,$85
        fma     $86,$97,$102,$86
        fma     $87,$97,$103,$87
        ai      $74,$74,16
        fma     $88,$98,$100,$88
        fma     $89,$98,$101,$89
        fma     $90,$98,$102,$90
        fma     $91,$98,$103,$91
        ai      $75,$75,16
        fma     $92,$99,$100,$92
        fma     $93,$99,$101,$93
        fma     $94,$99,$102,$94
        fma     $95,$99,$103,$95
        brnz    $70,quad_dot
        pack_four $80,$81,$82,$83,0
        pack_four $84,$85,$86,$87,16
        pack_four $88,$89,$90,$91,32
        pack_four $92,$93,$94,$95,48
        il      $14,64
        il      $15,0x20
        wrch    $16,$63
        wrch    $17,$52
        wrch    $18,$28
        wrch    $19,$14
        wrch    $20,$12
        wrch    $21,$15
        wrch    $22,$62
        wrch    $23,$12
        rdch    $16,$24
        ai      $28,$28,64
        brnz    $5,quad_repeat
        wrch    $30,$11
        br      command

.balign 16
quad_lo:
        .byte   0,1,2,3,4,5,6,7,16,17,18,19,20,21,22,23
quad_hi:
        .byte   8,9,10,11,12,13,14,15,24,25,26,27,28,29,30,31
quad_even:
        .byte   0,1,2,3,8,9,10,11,16,17,18,19,24,25,26,27
quad_odd:
        .byte   4,5,6,7,12,13,14,15,20,21,22,23,28,29,30,31
