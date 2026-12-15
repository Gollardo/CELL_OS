# A05-01. Same GETs as mapped, alternating x+W in [4096,14592)
# and [16384,26880). Tags 0/1 track the two input pairs. Tag 2
# protects the single output slot [14592,14720) until PUT completes.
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
        il      $39,1152
        il      $40,20480
        il      $41,1168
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
