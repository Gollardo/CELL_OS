/* Qwen 896-channel classifier. Four rows per tile, all FP32 in XDR.
 * Tags 0/1 alternate x and W at LS 4096 and 36864. Extent 17920 bytes
 * each. Tag 2 protects the single 64 byte output at LS 24576. */
.text
.global _start
_start:
        il      $3,0x4345
        wrch    $30,$3
        il      $4,1

echo:
        rdch    $3,$29
        ai      $3,$3,1
        wrch    $30,$3
        ai      $4,$4,-1
        brnz    $4,echo
        rdch    $5,$29
        brz     $5,done
        rdch    $6,$29
        rdch    $7,$29
        rdch    $8,$29
        rdch    $9,$29
        rdch    $30,$29
        rdch    $31,$29
.ifdef QWEN_QUAD
        rdch    $50,$29
        rdch    $51,$29
        rdch    $52,$29
        rdch    $53,$29
.ifdef QWEN_PACKED
        rdch    $116,$29
        rdch    $117,$29
.endif
.endif
        il      $10,0
        il      $11,1
        il      $12,2
        il      $26,14336
        wrch    $22,$11
        il      $34,14336
command:
        rdch    $5,$29
        brz     $5,done
.ifdef QWEN_QUAD
        rotmi   $54,$5,-24
        brnz    $54,quad
.endif
        rotmi   $27,$5,-8
        andi    $5,$5,255
        shli    $28,$27,6
        mpy     $27,$27,$26
        a       $27,$27,$31
        a       $28,$28,$9
.macro fetch_pair
        il      $15,0x40
        wrch    $16,$35
        wrch    $17,$6
        wrch    $18,$7
        wrch    $19,$39
        wrch    $20,$37
        wrch    $21,$15
        a       $13,$35,$39
        wrch    $16,$13
        wrch    $17,$30
        wrch    $18,$27
        wrch    $19,$34
        wrch    $20,$37
        wrch    $21,$15
        a       $27,$27,$26
.endm
        il      $35,4096
        il      $37,0
        il      $38,1
        il      $39,3584
        ila     $40,32768
        il      $41,3584
        il      $42,4
        fetch_pair
repeat:
        wrch    $22,$38
        wrch    $23,$12
        rdch    $16,$24
        or      $36,$35,$35
        ai      $5,$5,-1
        brz     $5,compute
# Start the next pair only within the current command.
        xor     $35,$35,$40
        xori    $37,$37,1
        xori    $38,$38,3
        fetch_pair
compute:
        a       $17,$36,$41
        il      $18,24576
        il      $19,4
row:
        il      $20,224
        or      $21,$36,$36
        il      $22,0
dot:
        lqd     $23,0($21)
        lqd     $24,0($17)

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
        il      $13,24576
        il      $14,64
        il      $15,0x20
        wrch    $16,$13
        wrch    $17,$8
        wrch    $18,$28
        wrch    $19,$14
        wrch    $20,$12
        wrch    $21,$15
        wrch    $22,$42
        wrch    $23,$12
        rdch    $16,$24
        ai      $28,$28,64
        brnz    $5,repeat
        wrch    $30,$11
        br      command
done:
        stop    0x1234
.ifdef QWEN_QUAD
.include "qwen/stream/quad.inc"
.endif
