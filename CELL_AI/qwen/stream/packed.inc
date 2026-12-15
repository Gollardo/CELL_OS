/* Signed INT4, 64 weights per BF16 scale. Keep both DMA slots independent.
 * A slot is 81920 bytes. On the widest layer each uncompressed tile is
 * 77824 bytes, the codes occupy [68096,77824), scales [77824,78432).
 * Expand forwards. Both inputs for group j are in registers before any
 * of its stores. For j<303, 256*(j+1) <= 68096 + 32*(j+1). */
.macro packed_setup
        rdch    $118,$29
        a       $118,$117,$118
        il      $119,1792
        il      $120,112
        il      $121,56
        ceqi    $69,$54,1
        brnz    $69,.Lpacked_dims\@
        il      $119,9728
        il      $120,608
        il      $121,304
.Lpacked_dims\@:
        mpy     $122,$27,$120
        a       $122,$122,$118
        mpy     $27,$27,$119
        a       $27,$27,$117
        or      $57,$119,$119
        ila     $123,68096
        ila     $124,77824
.endm

.macro packed_fetch
        il      $67,0x40
        a       $125,$35,$123
        wrch    $16,$125
        wrch    $17,$116
        wrch    $18,$27
        wrch    $19,$119
        wrch    $20,$37
        wrch    $21,$67
        a       $125,$35,$124
        wrch    $16,$125
        wrch    $17,$116
        wrch    $18,$122
        wrch    $19,$120
        wrch    $20,$37
        wrch    $21,$67
        a       $122,$122,$120
.endm

.macro expand16 src,off
        shufb   $80,$105,\src,$108
        shufb   $81,$105,\src,$109
        shufb   $82,$105,\src,$110
        shufb   $83,$105,\src,$111
        fs      $80,$80,$106
        fs      $81,$81,$106
        fs      $82,$82,$106
        fs      $83,$83,$106
        fm      $80,$80,$98
        fm      $81,$81,$98
        fm      $82,$82,$98
        fm      $83,$83,$98
        stqd    $80,\off($67)
        stqd    $81,\off+16($67)
        stqd    $82,\off+32($67)
        stqd    $83,\off+48($67)
.endm

.macro packed_unpack
        a       $65,$72,$123
        a       $66,$72,$124
        or      $67,$72,$72
        or      $68,$121,$121
        /* pack_four shares registers 104..111 with the unpacker. */
        il      $104,0
        ilhu    $105,0x4b00
        or      $106,$105,$105
        iohl    $106,8
        lqr     $107,scale_bf16
        lqr     $108,spread_a
        lqr     $109,spread_b
        lqr     $110,spread_c
        lqr     $111,spread_d
.Lscales\@:
        lqd     $69,0($66)
        ai      $66,$66,16
        il      $126,8
.Lgroups\@:
        lqd     $96,0($65)
        lqd     $97,16($65)
        shufb   $98,$69,$104,$107
        rotqbyi $69,$69,2
        rotmi   $99,$96,-4
        rotmi   $100,$97,-4
        andbi   $96,$96,15
        andbi   $97,$97,15
        andbi   $99,$99,15
        andbi   $100,$100,15
        expand16 $96,0
        expand16 $97,64
        expand16 $99,128
        expand16 $100,192
        ai      $65,$65,32
        ai      $67,$67,256
        ai      $68,$68,-1
        ai      $126,$126,-1
        brnz    $126,.Lgroups\@
        brnz    $68,.Lscales\@
.endm

.balign 16
scale_bf16:
        .byte   0,1,16,16,0,1,16,16,0,1,16,16,0,1,16,16
spread_a:
        .byte   0,1,2,16,0,1,2,17,0,1,2,18,0,1,2,19
spread_b:
        .byte   0,1,2,20,0,1,2,21,0,1,2,22,0,1,2,23
spread_c:
        .byte   0,1,2,24,0,1,2,25,0,1,2,26,0,1,2,27
spread_d:
        .byte   0,1,2,28,0,1,2,29,0,1,2,30,0,1,2,31
