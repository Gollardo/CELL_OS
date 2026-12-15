/* A03-05. x, output and aligned W base addresses are pinned for a projection.
 * A nonzero word carries (first_tile << 8) | count. The PPE bounds both.
 * W and output fit within their respective 4 GiB windows, checked by PPE. */
.ifdef QUICK
.set PIPELINE,1
.endif
.ifdef PIPELINE
.set MAPPED,1
.endif
.ifdef REUSE
.set MAPPED,1
.endif
.text
.global _start
_start:
        il      $3,0x4345
        wrch    $30,$3
.ifdef QUICK
        il      $4,1
.else
        il      $4,128
.endif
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
        il      $10,0
        il      $11,1
        il      $12,2
        il      $26,9216
        wrch    $22,$11
.ifdef MAPPED
# The model header takes 28 bytes. GET aligned data, then select bytes
# 12..27 starting at the second quadword. Last extra 100 bytes stay in LS.
        il      $34,9344
        lqr     $32,shift_mask
.endif
command:
        rdch    $5,$29
        brz     $5,done
        rotmi   $27,$5,-8
        andi    $5,$5,255
        shli    $28,$27,7
        mpy     $27,$27,$26
        a       $27,$27,$31
        a       $28,$28,$9
.ifdef PIPELINE
.include "experiments/spu/pipeline.inc"
.else
.ifndef REUSE
repeat:
.endif
        il      $13,4096
        il      $14,1152
        il      $15,0x40
        wrch    $16,$13
        wrch    $17,$6
        wrch    $18,$7
        wrch    $19,$14
        wrch    $20,$10
        wrch    $21,$15
.ifdef REUSE
# Keep x in LS for this command only. Restore GET after the PUT.
repeat:
        il      $15,0x40
.endif
        il      $13,5248
        wrch    $16,$13
        wrch    $17,$30
        wrch    $18,$27
.ifdef MAPPED
        wrch    $19,$34
.else
        wrch    $19,$26
.endif
        wrch    $20,$10
        wrch    $21,$15
        wrch    $23,$12
        rdch    $16,$24
.endif

.include "experiments/spu/dot.inc"

.ifdef MAPPED
        il      $13,14592
.else
        il      $13,14464
.endif
        il      $14,128
        il      $15,0x20
        wrch    $16,$13
        wrch    $17,$8
        wrch    $18,$28
        wrch    $19,$14
.ifdef PIPELINE
        wrch    $20,$12
        wrch    $21,$15
        wrch    $22,$42
        wrch    $23,$12
        rdch    $16,$24
        ai      $28,$28,128
        brnz    $5,repeat
        wrch    $30,$11
.else
        wrch    $20,$10
        wrch    $21,$15
        wrch    $23,$12
        rdch    $16,$24
        a       $27,$27,$26
        ai      $28,$28,128
        ai      $5,$5,-1
        brnz    $5,repeat
        wrch    $30,$16
.endif
        br      command
done:
        stop    0x1234
.ifdef MAPPED
.balign 16
shift_mask:
        .byte   12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27
.endif
