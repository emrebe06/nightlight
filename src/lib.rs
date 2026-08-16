use std::fmt;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

static LEASE_COUNTER: AtomicU64 = AtomicU64::new(1);

pub const FORM_NAME: &str = "RAUM";
pub const FORM_INVOCATION: &str = "BUYUR AKIL KATMANI: ÇÖZ";
pub const FORM_CLOSE_DIRECTIVE: &str = "ÇÖZÜM DOĞRULANDI: FORMU KAPAT";

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RuntimeSignals {
    pub goal: String,
    pub last_verified_step: Option<String>,
    pub darkness: Vec<String>,
    pub last_failed_approach: Option<String>,
    pub context_available: bool,
    pub next_step_available: bool,
    pub verified_progress: bool,
    pub consecutive_failures: u32,
}

impl RuntimeSignals {
    pub fn validate(&self) -> Result<(), FormError> {
        if self.goal.trim().is_empty() {
            return Err(FormError::EmptyGoal);
        }
        Ok(())
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct XorSignals {
    pub progress: bool,
    pub stuck: bool,
    pub xor_open: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum GateDecision {
    ContinueGuidance,
    Observe,
    ActivateForm,
    ConflictLock,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct GateAssessment {
    pub signals: XorSignals,
    pub decision: GateDecision,
    pub explanation: &'static str,
}

/// The gate opens only when exactly one trustworthy interpretation is true.
///
/// `progress ^ stuck` is deliberately literal. If both are true, runtime state
/// contradicts itself and the form fails closed. If neither is true, more
/// observation is needed and the form stays closed.
pub fn assess(signals: &RuntimeSignals) -> Result<GateAssessment, FormError> {
    signals.validate()?;

    let progress =
        signals.verified_progress && signals.context_available && signals.next_step_available;
    let stuck = !signals.context_available
        || !signals.next_step_available
        || signals.consecutive_failures >= 2;
    let xor_open = progress ^ stuck;

    let (decision, explanation) = match (xor_open, progress, stuck) {
        (true, true, false) => (
            GateDecision::ContinueGuidance,
            "Verified progress exists; motivation remains a bounded reminder, not a form.",
        ),
        (true, false, true) => (
            GateDecision::ActivateForm,
            "The runtime is genuinely stuck; grant one bounded reasoning form.",
        ),
        (false, false, false) => (
            GateDecision::Observe,
            "Neither progress nor a real block is established; gather one more signal.",
        ),
        (false, true, true) => (
            GateDecision::ConflictLock,
            "Progress and stuck are both asserted; state is contradictory, so fail closed.",
        ),
        _ => unreachable!("boolean XOR exhausts all states"),
    };

    Ok(GateAssessment {
        signals: XorSignals {
            progress,
            stuck,
            xor_open,
        },
        decision,
        explanation,
    })
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MotivationAnchor {
    pub target: String,
    pub last_verified_step: String,
    pub message: String,
}

impl MotivationAnchor {
    fn from_signals(signals: &RuntimeSignals) -> Self {
        let last = signals
            .last_verified_step
            .clone()
            .unwrap_or_else(|| "Henüz doğrulanmış adım yok".to_string());
        let message = format!(
            "Hedef hâlâ orada: {}. Kaybolmadın; son doğrulanmış izin: {}. \
             Bütün yolu çözme. Karanlıktaki tek küçük deneyi görünür yap.",
            signals.goal, last
        );
        Self {
            target: signals.goal.clone(),
            last_verified_step: last,
            message,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LeaseState {
    Active,
    Closed,
    Revoked,
    Expired,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ReasoningForm {
    pub lease_id: String,
    pub form_name: &'static str,
    pub invocation: &'static str,
    pub goal_lock: String,
    pub motivation: MotivationAnchor,
    pub darkness: Vec<String>,
    pub failed_approach: Option<String>,
    pub action_budget: u8,
    pub state: LeaseState,
    pub assignment: Vec<&'static str>,
}

impl ReasoningForm {
    fn new(signals: &RuntimeSignals) -> Self {
        Self {
            lease_id: new_lease_id(),
            form_name: FORM_NAME,
            invocation: FORM_INVOCATION,
            goal_lock: signals.goal.clone(),
            motivation: MotivationAnchor::from_signals(signals),
            darkness: signals.darkness.clone(),
            failed_approach: signals.last_failed_approach.clone(),
            action_budget: 1,
            state: LeaseState::Active,
            assignment: vec![
                "Hedefi değiştirme veya genişletme.",
                "Bilinen, çıkarılan ve bilinmeyenleri ayrı yaz.",
                "Başarısız yaklaşımı aynen tekrarlama.",
                "En fazla üç açıklayıcı hipotez üret.",
                "En küçük ayırıcı ve doğrulanabilir deneyi seç.",
                "Sonuç yerine kanıt veya karşı-kanıt döndür.",
                "Doğrulanmış ilerleme oluşunca gücü bırak ve formu kapat.",
            ],
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ResolutionProof {
    pub lease_id: String,
    pub goal: String,
    pub evidence_ref: String,
    pub verified_progress: bool,
    pub next_step_visible: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FormClosure {
    pub lease_id: String,
    pub directive: &'static str,
    pub evidence_ref: String,
}

#[derive(Debug, Default)]
pub struct FormController {
    active: Option<ReasoningForm>,
}

impl FormController {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn active(&self) -> Option<&ReasoningForm> {
        self.active.as_ref()
    }

    pub fn open(&mut self, signals: &RuntimeSignals) -> Result<&ReasoningForm, FormError> {
        if self.active.is_some() {
            return Err(FormError::FormAlreadyActive);
        }
        let assessment = assess(signals)?;
        if assessment.decision != GateDecision::ActivateForm {
            return Err(FormError::GateDenied(assessment.decision));
        }
        self.active = Some(ReasoningForm::new(signals));
        Ok(self.active.as_ref().expect("form was just inserted"))
    }

    /// Consumes the form's only reasoning action.
    pub fn consume_action(&mut self, lease_id: &str, current_goal: &str) -> Result<(), FormError> {
        let form = self.active.as_mut().ok_or(FormError::NoActiveForm)?;
        ensure_lease(form, lease_id)?;
        if form.goal_lock != current_goal {
            form.state = LeaseState::Revoked;
            self.active = None;
            return Err(FormError::GoalDrift);
        }
        if form.action_budget == 0 {
            form.state = LeaseState::Expired;
            self.active = None;
            return Err(FormError::BudgetExhausted);
        }
        form.action_budget -= 1;
        Ok(())
    }

    pub fn close_with_proof(&mut self, proof: ResolutionProof) -> Result<FormClosure, FormError> {
        let form = self.active.as_mut().ok_or(FormError::NoActiveForm)?;
        ensure_lease(form, &proof.lease_id)?;
        if proof.goal != form.goal_lock {
            form.state = LeaseState::Revoked;
            self.active = None;
            return Err(FormError::GoalDrift);
        }
        if !proof.verified_progress {
            return Err(FormError::UnverifiedResolution);
        }
        if !proof.next_step_visible {
            return Err(FormError::NextStepStillDark);
        }
        if proof.evidence_ref.trim().is_empty() {
            return Err(FormError::MissingEvidence);
        }

        form.state = LeaseState::Closed;
        let closure = FormClosure {
            lease_id: proof.lease_id,
            directive: FORM_CLOSE_DIRECTIVE,
            evidence_ref: proof.evidence_ref,
        };
        self.active = None;
        Ok(closure)
    }

    pub fn revoke(&mut self, reason: &str) -> Result<String, FormError> {
        if reason.trim().is_empty() {
            return Err(FormError::MissingRevokeReason);
        }
        let mut form = self.active.take().ok_or(FormError::NoActiveForm)?;
        form.state = LeaseState::Revoked;
        Ok(format!("FORM REVOKED: {reason}"))
    }
}

fn ensure_lease(form: &ReasoningForm, lease_id: &str) -> Result<(), FormError> {
    if form.lease_id != lease_id {
        return Err(FormError::LeaseMismatch);
    }
    if form.state != LeaseState::Active {
        return Err(FormError::NoActiveForm);
    }
    Ok(())
}

fn new_lease_id() -> String {
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let count = LEASE_COUNTER.fetch_add(1, Ordering::Relaxed);
    format!("form-{nanos:x}-{count:x}")
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum FormError {
    EmptyGoal,
    FormAlreadyActive,
    NoActiveForm,
    GateDenied(GateDecision),
    LeaseMismatch,
    GoalDrift,
    BudgetExhausted,
    MissingEvidence,
    UnverifiedResolution,
    NextStepStillDark,
    MissingRevokeReason,
}

impl fmt::Display for FormError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::EmptyGoal => write!(f, "goal cannot be empty"),
            Self::FormAlreadyActive => write!(f, "a reasoning form is already active"),
            Self::NoActiveForm => write!(f, "no active reasoning form"),
            Self::GateDenied(decision) => {
                write!(f, "XOR gate denied form activation: {decision:?}")
            }
            Self::LeaseMismatch => write!(f, "form lease does not match"),
            Self::GoalDrift => write!(f, "goal drift detected; form revoked"),
            Self::BudgetExhausted => write!(f, "reasoning form action budget exhausted"),
            Self::MissingEvidence => write!(f, "resolution requires an evidence reference"),
            Self::UnverifiedResolution => write!(f, "resolution is not verified"),
            Self::NextStepStillDark => write!(f, "resolution did not make the next step visible"),
            Self::MissingRevokeReason => write!(f, "revocation reason cannot be empty"),
        }
    }
}

impl std::error::Error for FormError {}

#[cfg(test)]
mod tests {
    use super::*;

    fn stuck() -> RuntimeSignals {
        RuntimeSignals {
            goal: "Finish the declared LLM training mission".into(),
            last_verified_step: Some("G4_DATA".into()),
            darkness: vec!["Loss mask failure has no known cause".into()],
            last_failed_approach: Some("Retried the same formatter".into()),
            context_available: true,
            next_step_available: false,
            verified_progress: false,
            consecutive_failures: 2,
        }
    }

    #[test]
    fn literal_xor_opens_only_for_one_signal() {
        let assessment = assess(&stuck()).unwrap();
        assert!(!assessment.signals.progress);
        assert!(assessment.signals.stuck);
        assert!(assessment.signals.xor_open);
        assert_eq!(assessment.decision, GateDecision::ActivateForm);
    }

    #[test]
    fn conflicting_progress_and_failure_fails_closed() {
        let mut signals = stuck();
        signals.next_step_available = true;
        signals.verified_progress = true;
        let assessment = assess(&signals).unwrap();
        assert!(assessment.signals.progress);
        assert!(assessment.signals.stuck);
        assert!(!assessment.signals.xor_open);
        assert_eq!(assessment.decision, GateDecision::ConflictLock);
    }

    #[test]
    fn form_is_target_locked_and_single_use() {
        let signals = stuck();
        let mut controller = FormController::new();
        let form = controller.open(&signals).unwrap().clone();
        assert_eq!(form.invocation, FORM_INVOCATION);
        assert_eq!(form.action_budget, 1);
        controller
            .consume_action(&form.lease_id, &signals.goal)
            .unwrap();
        let second = controller.consume_action(&form.lease_id, &signals.goal);
        assert_eq!(second, Err(FormError::BudgetExhausted));
        assert!(controller.active().is_none());
    }

    #[test]
    fn form_closes_only_with_verified_progress() {
        let signals = stuck();
        let mut controller = FormController::new();
        let lease = controller.open(&signals).unwrap().lease_id.clone();
        let bad = ResolutionProof {
            lease_id: lease.clone(),
            goal: signals.goal.clone(),
            evidence_ref: String::new(),
            verified_progress: false,
            next_step_visible: false,
        };
        assert_eq!(
            controller.close_with_proof(bad),
            Err(FormError::UnverifiedResolution)
        );
        let good = ResolutionProof {
            lease_id: lease,
            goal: signals.goal,
            evidence_ref: "test://loss-mask-fixed".into(),
            verified_progress: true,
            next_step_visible: true,
        };
        let closure = controller.close_with_proof(good).unwrap();
        assert_eq!(closure.directive, FORM_CLOSE_DIRECTIVE);
        assert!(controller.active().is_none());
    }

    #[test]
    fn goal_drift_revokes_the_form() {
        let signals = stuck();
        let mut controller = FormController::new();
        let lease = controller.open(&signals).unwrap().lease_id.clone();
        let result = controller.consume_action(&lease, "A different goal");
        assert_eq!(result, Err(FormError::GoalDrift));
        assert!(controller.active().is_none());
    }
}
