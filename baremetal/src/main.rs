#![no_std]
#![no_main]

use core::panic::PanicInfo;

use nightlight_baremetal::form::RecoveryController;
use nightlight_baremetal::{lowlevel, serial};
use nightlight_baremetal::state::StateMachine;

#[unsafe(no_mangle)]
pub extern "C" fn nightlight_rust_main() -> ! {
    serial::init();
    serial::write_str("NIGHTLIGHT BARE METAL\n");
    serial::write_str("LLM may request recovery; only a human grant can open the form.\n");

    let machine = StateMachine::new();
    let controller = RecoveryController::new();

    if !machine.execution_mode_valid() || controller.active_form().is_some() {
        serial::write_str("FAIL-CLOSED: invalid boot state\n");
        lowlevel::halt();
    }

    serial::write_str("STATE=NORMAL XOR=VALID FORM=CLOSED\n");
    loop {
        lowlevel::cpu_relax();
    }
}

#[panic_handler]
fn panic(_info: &PanicInfo<'_>) -> ! {
    serial::write_str("PANIC: FORM REVOKED; EXECUTION HALTED\n");
    lowlevel::halt()
}
