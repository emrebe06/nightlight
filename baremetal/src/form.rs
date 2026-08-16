use crate::policy::{CapabilityLease, HumanGrant};
use crate::state::{StateMachine, TransitionError};

pub const FORM_INVOCATION: &str = "BUYUR AKIL KATMANI: ÇÖZ";
pub const FORM_CLOSE: &str = "DOĞRULANMIŞ İLERLEME BULUNDU: FORMU KAPAT";
pub const MOTIVATION_DIRECTIVE: &str =
    "Hedef hâlâ orada. Son doğrulanmış izden ayrılma; bütün yolu değil, karanlıktaki en küçük doğrulanabilir adımı görünür yap.";
pub const PERSISTENCE_DIRECTIVE: &str =
    "İlk hata bırakma koşulu değildir. Kanıt çıkar, aynı denemeyi tekrarlama ve yetki sınırı içinde yeni küçük deney üret.";

#[derive(Clone, Copy)]
pub struct RecoveryRequest {
    pub goal_id: u64,
    pub requested_capabilities: u64,
    pub last_verified_step: u16,
    pub failure_code: u32,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FormError {
    HumanGrantRequired,
    GoalMismatch,
    CapabilityEscalation,
    GrantExpired,
    StateTransition,
    NoActiveForm,
    LeaseMismatch,
    BudgetExhausted,
    ReauthorizationRequired,
    MissingEvidence,
}

impl From<TransitionError> for FormError {
    fn from(_: TransitionError) -> Self {
        Self::StateTransition
    }
}

#[derive(Clone, Copy)]
pub struct ResolutionReceipt {
    pub lease_id: u64,
    pub goal_id: u64,
    pub evidence_id: u64,
    pub verified_progress: bool,
    pub next_step_visible: bool,
}

#[derive(Clone, Copy)]
pub struct RecoveryForm {
    pub lease_id: u64,
    pub goal_id: u64,
    pub last_verified_step: u16,
    pub failure_code: u32,
    pub attempt: u16,
    pub max_attempts: u16,
    per_form_actions: u16,
    lease: CapabilityLease,
}

#[derive(Clone, Copy)]
pub struct MotivationPulse {
    pub goal_id: u64,
    pub last_verified_step: u16,
    pub motivation: &'static str,
    pub persistence: &'static str,
}

impl RecoveryForm {
    pub fn permits(&self, capability: u64, now_tick: u64) -> bool {
        self.lease.permits(capability, now_tick)
    }

    pub const fn remaining_actions(&self) -> u16 {
        self.lease.remaining_actions()
    }

    pub const fn motivation_pulse(&self) -> MotivationPulse {
        MotivationPulse {
            goal_id: self.goal_id,
            last_verified_step: self.last_verified_step,
            motivation: MOTIVATION_DIRECTIVE,
            persistence: PERSISTENCE_DIRECTIVE,
        }
    }
}

pub struct RecoveryController {
    form: Option<RecoveryForm>,
    lease_counter: u64,
}

impl RecoveryController {
    pub const fn new() -> Self {
        Self {
            form: None,
            lease_counter: 0,
        }
    }

    pub const fn active_form(&self) -> Option<&RecoveryForm> {
        self.form.as_ref()
    }

    /// Only a sealed HumanGrant can cross UNCERTAIN -> RECOVERY.
    pub fn open(
        &mut self,
        machine: &mut StateMachine,
        request: RecoveryRequest,
        grant: HumanGrant,
        now_tick: u64,
    ) -> Result<&RecoveryForm, FormError> {
        if self.form.is_some() {
            return Err(FormError::HumanGrantRequired);
        }
        if request.goal_id != grant.goal_id() {
            return Err(FormError::GoalMismatch);
        }
        if now_tick > grant.deadline_tick() {
            return Err(FormError::GrantExpired);
        }
        if request.requested_capabilities & !grant.capabilities() != 0 {
            return Err(FormError::CapabilityEscalation);
        }
        machine.enter_recovery()?;
        self.lease_counter = self.lease_counter.wrapping_add(1);
        self.form = Some(RecoveryForm {
            lease_id: grant.nonce() ^ self.lease_counter,
            goal_id: request.goal_id,
            last_verified_step: request.last_verified_step,
            failure_code: request.failure_code,
            attempt: 1,
            max_attempts: grant.max_attempts(),
            per_form_actions: grant.actions_per_form(),
            lease: CapabilityLease::new(
                request.requested_capabilities,
                grant.deadline_tick(),
                grant.actions_per_form(),
            ),
        });
        self.form.as_ref().ok_or(FormError::NoActiveForm)
    }

    /// Every executor operation burns one capability-budget unit.
    pub fn authorize_action(
        &mut self,
        lease_id: u64,
        capability: u64,
        now_tick: u64,
    ) -> Result<(), FormError> {
        let form = self.form.as_mut().ok_or(FormError::NoActiveForm)?;
        if form.lease_id != lease_id {
            return Err(FormError::LeaseMismatch);
        }
        if !form.lease.permits(capability, now_tick) || !form.lease.consume() {
            return Err(FormError::BudgetExhausted);
        }
        Ok(())
    }

    /// Failure does not abandon the mission. It rotates a tiny form lease under
    /// the same human grant, without adding capabilities or extending time.
    pub fn continue_after_failure(
        &mut self,
        machine: &mut StateMachine,
        now_tick: u64,
    ) -> Result<u64, FormError> {
        let form = self.form.as_mut().ok_or(FormError::NoActiveForm)?;
        if form.attempt >= form.max_attempts || now_tick > form.lease_deadline() {
            form.lease.revoke();
            self.form = None;
            machine.recovery_needs_reauthorization()?;
            return Err(FormError::ReauthorizationRequired);
        }
        form.attempt += 1;
        self.lease_counter = self.lease_counter.wrapping_add(1);
        form.lease_id = form.lease_id.rotate_left(13) ^ self.lease_counter;
        form.lease = CapabilityLease::new(
            form.capability_mask(),
            form.lease_deadline(),
            form.per_form_actions,
        );
        Ok(form.lease_id)
    }

    /// Verified progress forcibly revokes capability power and closes the form.
    pub fn close_verified(
        &mut self,
        machine: &mut StateMachine,
        receipt: ResolutionReceipt,
    ) -> Result<&'static str, FormError> {
        let form = self.form.as_mut().ok_or(FormError::NoActiveForm)?;
        if form.lease_id != receipt.lease_id {
            return Err(FormError::LeaseMismatch);
        }
        if form.goal_id != receipt.goal_id {
            form.lease.revoke();
            self.form = None;
            machine.lock();
            return Err(FormError::GoalMismatch);
        }
        if !receipt.verified_progress || !receipt.next_step_visible || receipt.evidence_id == 0 {
            return Err(FormError::MissingEvidence);
        }
        form.lease.revoke();
        self.form = None;
        machine.mark_verified()?;
        Ok(FORM_CLOSE)
    }

    pub fn revoke(&mut self, machine: &mut StateMachine) {
        if let Some(form) = self.form.as_mut() {
            form.lease.revoke();
        }
        self.form = None;
        machine.lock();
    }
}

impl RecoveryForm {
    const fn capability_mask(&self) -> u64 {
        self.lease.mask()
    }

    const fn lease_deadline(&self) -> u64 {
        self.lease.deadline_tick()
    }
}
