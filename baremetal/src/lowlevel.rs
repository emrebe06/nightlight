unsafe extern "C" {
    fn nightlight_xor_guard(normal: u8, recovery: u8) -> u8;
    fn nightlight_out8(port: u16, value: u8);
    fn nightlight_in8(port: u16) -> u8;
    fn nightlight_cpu_relax();
    fn nightlight_halt() -> !;
}

#[inline]
pub fn xor_guard(normal: bool, recovery: bool) -> bool {
    // SAFETY: leaf assembly reads only the two register arguments and returns 0/1.
    unsafe { nightlight_xor_guard(normal as u8, recovery as u8) == 1 }
}

#[inline]
pub unsafe fn out8(port: u16, value: u8) {
    // SAFETY: caller owns the I/O capability and selected port.
    unsafe { nightlight_out8(port, value) }
}

#[inline]
pub unsafe fn in8(port: u16) -> u8 {
    // SAFETY: caller owns the I/O capability and selected port.
    unsafe { nightlight_in8(port) }
}

#[inline]
pub fn cpu_relax() {
    // SAFETY: PAUSE has no memory side effects.
    unsafe { nightlight_cpu_relax() }
}

pub fn halt() -> ! {
    // SAFETY: terminal fail-closed path; interrupts remain disabled.
    unsafe { nightlight_halt() }
}

