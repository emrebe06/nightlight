.section .multiboot_header,"a"
.align 8
header_start:
    .long 0xE85250D6
    .long 0
    .long header_end - header_start
    .long -(0xE85250D6 + 0 + (header_end - header_start))
    .short 0
    .short 0
    .long 8
header_end:

.section .boot,"ax"
.global _start
.type _start,@function
_start:
    cli
    lea stack_top(%rip), %rsp
    and $-16, %rsp
    xor %rbp, %rbp
    call nightlight_rust_main
1:
    hlt
    jmp 1b
.size _start, .-_start

.section .bss,"aw",@nobits
.align 16
stack_bottom:
    .skip 65536
stack_top:
