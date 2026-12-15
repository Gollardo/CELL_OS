/* Native SPU image, no loader, stack or callbacks. Entry is LS address 0.
 * A03-01. Interrupt mailbox ready word and 128 checked round trips.
 * A03-02. Two private 64-bit addresses supplied once by the owning PPE.
 * LS [4096,14464) holds x and W, [14464,14592) holds replicated sums.
 */
.text
.global _start
_start:
        il      $3,0x4345
        wrch    $30,$3
        il      $4,128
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
        il      $10,0
        il      $11,1
        il      $12,2
        wrch    $22,$11
# A03-04 only. Command length counts successive 10752-byte Block records.
# PPE checks each whole array stays in one 4 GiB window before dispatch.
.ifdef TILES
        il      $26,10752
.endif
command:
        rdch    $5,$29
        brz     $5,done
.ifdef TILES
        or      $27,$7,$7
        or      $28,$9,$9
.endif
repeat:
        il      $13,4096
        il      $14,10368
        il      $15,0x40
        wrch    $16,$13
        wrch    $17,$6
.ifdef TILES
        wrch    $18,$27
.else
        wrch    $18,$7
.endif
        wrch    $19,$14
        wrch    $20,$10
        wrch    $21,$15
        wrch    $23,$12
        rdch    $16,$24

.include "experiments/spu/dot.inc"

        il      $13,14464
        il      $14,128
        il      $15,0x20
        wrch    $16,$13
        wrch    $17,$8
.ifdef TILES
        wrch    $18,$28
.else
        wrch    $18,$9
.endif
        wrch    $19,$14
        wrch    $20,$10
        wrch    $21,$15
        wrch    $23,$12
        rdch    $16,$24
.ifdef TILES
        a       $27,$27,$26
        a       $28,$28,$26
.endif
        ai      $5,$5,-1
        brnz    $5,repeat
        wrch    $30,$16
        br      command
done:
        stop    0x1234
