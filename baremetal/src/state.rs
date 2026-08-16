use crate::lowlevel;

pub const MODE_NORMAL: u8 = 0b0000_0001;
pub const MODE_RECOVERY: u8 = 0b0000_0010;

#[repr(u8)]
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RuntimeState {
    Normal = 1,
    Uncertain = 2,
    Recovery = 3,
    Verified = 4,
    Locked = 5,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TransitionError {
    InvalidTransition,
    ExecutionModeConflict,
}

pub struct StateMachine {
    state: RuntimeState,
    mode_bits: u8,
}

impl StateMachine {
    pub const fn new() -> Self {
        Self {
            state: RuntimeState::Normal,
            mode_bits: MODE_NORMAL,
        }
    }

    pub const fn state(&self) -> RuntimeState {
        self.state
    }

    pub fn execution_mode_valid(&self) -> bool {
        let normal = self.mode_bits & MODE_NORMAL != 0;
        let recovery = self.mode_bits & MODE_RECOVERY != 0;
        lowlevel::xor_guard(normal, recovery)
    }

    pub fn report_uncertain(&mut self) -> Result<(), TransitionError> {
        if self.state != RuntimeState::Normal || !self.execution_mode_valid() {
            return Err(TransitionError::InvalidTransition);
        }
        self.state = RuntimeState::Uncertain;
        self.mode_bits = 0;
        Ok(())
    }

    pub(crate) fn enter_recovery(&mut self) -> Result<(), TransitionError> {
        if self.state != RuntimeState::Uncertain {
            return Err(TransitionError::InvalidTransition);
        }
        self.state = RuntimeState::Recovery;
        self.mode_bits = MODE_RECOVERY;
        self.require_exclusive_mode()
    }

    pub(crate) fn mark_verified(&mut self) -> Result<(), TransitionError> {
        if self.state != RuntimeState::Recovery || !self.execution_mode_valid() {
            return Err(TransitionError::InvalidTransition);
        }
        self.state = RuntimeState::Verified;
        self.mode_bits = 0;
        Ok(())
    }

    pub(crate) fn recovery_needs_reauthorization(&mut self) -> Result<(), TransitionError> {
        if self.state != RuntimeState::Recovery {
            return Err(TransitionError::InvalidTransition);
        }
        self.state = RuntimeState::Uncertain;
        self.mode_bits = 0;
        Ok(())
    }

    pub fn acknowledge_verified(&mut self) -> Result<(), TransitionError> {
        if self.state != RuntimeState::Verified {
            return Err(TransitionError::InvalidTransition);
        }
        self.state = RuntimeState::Normal;
        self.mode_bits = MODE_NORMAL;
        self.require_exclusive_mode()
    }

    pub(crate) fn lock(&mut self) {
        self.state = RuntimeState::Locked;
        self.mode_bits = 0;
    }

    fn require_exclusive_mode(&mut self) -> Result<(), TransitionError> {
        if self.execution_mode_valid() {
            Ok(())
        } else {
            self.lock();
            Err(TransitionError::ExecutionModeConflict)
        }
    }
}
