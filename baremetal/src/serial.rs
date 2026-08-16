use crate::lowlevel;

const COM1: u16 = 0x3F8;

pub fn init() {
    // SAFETY: early boot owns COM1 and no concurrent driver exists.
    unsafe {
        lowlevel::out8(COM1 + 1, 0x00);
        lowlevel::out8(COM1 + 3, 0x80);
        lowlevel::out8(COM1, 0x03);
        lowlevel::out8(COM1 + 1, 0x00);
        lowlevel::out8(COM1 + 3, 0x03);
        lowlevel::out8(COM1 + 2, 0xC7);
        lowlevel::out8(COM1 + 4, 0x0B);
    }
}

pub fn write_byte(byte: u8) {
    while unsafe { lowlevel::in8(COM1 + 5) } & 0x20 == 0 {
        lowlevel::cpu_relax();
    }
    // SAFETY: COM1 was initialized by this runtime.
    unsafe { lowlevel::out8(COM1, byte) };
}

pub fn write_str(text: &str) {
    for byte in text.bytes() {
        if byte == b'\n' {
            write_byte(b'\r');
        }
        write_byte(byte);
    }
}

