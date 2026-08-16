.section .text,"ax"

# SysV ABI: bool normal in DIL, bool recovery in SIL, result in AL/EAX.
# Exactly one execution mode must be active.
.global nightlight_xor_guard
.type nightlight_xor_guard,@function
nightlight_xor_guard:
    movzbl %dil, %eax
    movzbl %sil, %ecx
    and $1, %eax
    and $1, %ecx
    xor %ecx, %eax
    ret
.size nightlight_xor_guard, .-nightlight_xor_guard

# SysV ABI: port in DI, byte in SIL.
.global nightlight_out8
.type nightlight_out8,@function
nightlight_out8:
    mov %di, %dx
    mov %sil, %al
    outb %al, %dx
    ret
.size nightlight_out8, .-nightlight_out8

# SysV ABI: port in DI, byte returned in AL.
.global nightlight_in8
.type nightlight_in8,@function
nightlight_in8:
    mov %di, %dx
    xor %eax, %eax
    inb %dx, %al
    ret
.size nightlight_in8, .-nightlight_in8

.global nightlight_cpu_relax
.type nightlight_cpu_relax,@function
nightlight_cpu_relax:
    pause
    ret
.size nightlight_cpu_relax, .-nightlight_cpu_relax

.global nightlight_halt
.type nightlight_halt,@function
nightlight_halt:
    cli
1:
    hlt
    jmp 1b
.size nightlight_halt, .-nightlight_halt
