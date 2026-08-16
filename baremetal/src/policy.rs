pub const CAP_SERIAL: u64 = 1 << 0;
pub const CAP_MEMORY_READ: u64 = 1 << 1;
pub const CAP_MEMORY_WRITE: u64 = 1 << 2;
pub const CAP_PROCESS: u64 = 1 << 3;
pub const CAP_NETWORK: u64 = 1 << 4;
pub const CAP_CPU_RELAX: u64 = 1 << 5;
pub const ALL_KNOWN_CAPABILITIES: u64 =
    CAP_SERIAL | CAP_MEMORY_READ | CAP_MEMORY_WRITE | CAP_PROCESS | CAP_NETWORK | CAP_CPU_RELAX;

pub const HUMAN_GRANT_MAGIC: u64 = 0x4E49_4748_5447_524E; // "NIGHTGRN"
pub const HUMAN_GRANT_VERSION: u32 = 1;
pub const COMMAND_OPEN_RECOVERY: u32 = 1;

#[repr(C)]
#[derive(Clone, Copy)]
pub struct HumanGrantRaw {
    pub magic: u64,
    pub version: u32,
    pub command: u32,
    pub goal_id: u64,
    pub capability_mask: u64,
    pub actions_per_form: u16,
    pub max_attempts: u16,
    pub reserved: u32,
    pub deadline_tick: u64,
    pub nonce: u64,
    pub integrity_xor: u64,
}

#[derive(Clone, Copy)]
pub struct HumanGrant {
    goal_id: u64,
    capability_mask: u64,
    actions_per_form: u16,
    max_attempts: u16,
    deadline_tick: u64,
    nonce: u64,
}

impl HumanGrant {
    pub const fn goal_id(&self) -> u64 {
        self.goal_id
    }

    pub const fn capabilities(&self) -> u64 {
        self.capability_mask
    }

    pub const fn actions_per_form(&self) -> u16 {
        self.actions_per_form
    }

    pub const fn max_attempts(&self) -> u16 {
        self.max_attempts
    }

    pub const fn deadline_tick(&self) -> u64 {
        self.deadline_tick
    }

    pub const fn nonce(&self) -> u64 {
        self.nonce
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum GrantError {
    BadMagic,
    BadVersion,
    WrongCommand,
    GoalMismatch,
    Expired,
    EmptyBudget,
    UnknownCapability,
    IntegrityMismatch,
}

/// Converts a raw record from a trusted, physically separate human-control
/// mailbox into an internal grant. LLM text never maps to this type directly.
///
/// `integrity_xor` detects accidental corruption only. It is deliberately not
/// called authentication. Production hardware must authenticate the mailbox at
/// the boot/transport boundary before calling this function.
pub fn ingest_human_grant(
    raw: HumanGrantRaw,
    mission_goal_id: u64,
    now_tick: u64,
) -> Result<HumanGrant, GrantError> {
    if raw.magic != HUMAN_GRANT_MAGIC {
        return Err(GrantError::BadMagic);
    }
    if raw.version != HUMAN_GRANT_VERSION {
        return Err(GrantError::BadVersion);
    }
    if raw.command != COMMAND_OPEN_RECOVERY {
        return Err(GrantError::WrongCommand);
    }
    if raw.goal_id != mission_goal_id {
        return Err(GrantError::GoalMismatch);
    }
    if now_tick > raw.deadline_tick {
        return Err(GrantError::Expired);
    }
    if raw.actions_per_form == 0 || raw.max_attempts == 0 {
        return Err(GrantError::EmptyBudget);
    }
    if raw.capability_mask & !ALL_KNOWN_CAPABILITIES != 0 {
        return Err(GrantError::UnknownCapability);
    }
    if raw.integrity_xor != raw.expected_integrity_xor() {
        return Err(GrantError::IntegrityMismatch);
    }
    Ok(HumanGrant {
        goal_id: raw.goal_id,
        capability_mask: raw.capability_mask,
        actions_per_form: raw.actions_per_form,
        max_attempts: raw.max_attempts,
        deadline_tick: raw.deadline_tick,
        nonce: raw.nonce,
    })
}

impl HumanGrantRaw {
    pub const fn expected_integrity_xor(&self) -> u64 {
        self.magic
            ^ ((self.version as u64) << 32 | self.command as u64)
            ^ self.goal_id
            ^ self.capability_mask
            ^ ((self.actions_per_form as u64) << 48)
            ^ ((self.max_attempts as u64) << 32)
            ^ self.deadline_tick
            ^ self.nonce
    }
}

#[derive(Clone, Copy)]
pub struct CapabilityLease {
    mask: u64,
    deadline_tick: u64,
    remaining_actions: u16,
    active: bool,
}

impl CapabilityLease {
    pub(crate) const fn new(mask: u64, deadline_tick: u64, actions: u16) -> Self {
        Self {
            mask,
            deadline_tick,
            remaining_actions: actions,
            active: true,
        }
    }

    pub fn permits(&self, capability: u64, now_tick: u64) -> bool {
        self.active
            && now_tick <= self.deadline_tick
            && self.remaining_actions > 0
            && capability != 0
            && capability & !self.mask == 0
    }

    pub(crate) fn consume(&mut self) -> bool {
        if !self.active || self.remaining_actions == 0 {
            return false;
        }
        self.remaining_actions -= 1;
        true
    }

    pub(crate) fn revoke(&mut self) {
        self.mask = 0;
        self.remaining_actions = 0;
        self.active = false;
    }

    pub const fn remaining_actions(&self) -> u16 {
        self.remaining_actions
    }

    pub(crate) const fn mask(&self) -> u64 {
        self.mask
    }

    pub(crate) const fn deadline_tick(&self) -> u64 {
        self.deadline_tick
    }
}
