use crate::form::{FormError, RecoveryController};
use crate::lowlevel;
use crate::policy::{CAP_CPU_RELAX, CAP_SERIAL};

#[derive(Clone, Copy)]
pub enum Operation {
    SerialWrite { port: u16, byte: u8 },
    CpuRelax,
}

pub struct RustExecutor;

impl RustExecutor {
    pub const fn new() -> Self {
        Self
    }

    pub fn execute(
        &mut self,
        controller: &mut RecoveryController,
        lease_id: u64,
        operation: Operation,
        now_tick: u64,
    ) -> Result<(), FormError> {
        let capability = match operation {
            Operation::SerialWrite { .. } => CAP_SERIAL,
            Operation::CpuRelax => CAP_CPU_RELAX,
        };
        controller.authorize_action(lease_id, capability, now_tick)?;
        match operation {
            Operation::SerialWrite { port, byte } => {
                // SAFETY: policy gate consumed an active CAP_SERIAL lease first.
                unsafe { lowlevel::out8(port, byte) };
            }
            Operation::CpuRelax => lowlevel::cpu_relax(),
        }
        Ok(())
    }
}
